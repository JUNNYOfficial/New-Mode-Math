"""P4: a new Metamath-only dependency-ordered partition; P0 remains unchanged."""
from __future__ import annotations
import argparse
import collections
import gzip
import hashlib
import heapq
import json
import subprocess
import tempfile
from pathlib import Path
from . import corpus_quality as q
from .metamath_graph import TOKENS,write_jsonl
from .verify_metamath import git_blob_sha
from .benchmark import group_key

PARTS=("train","validation","test")


def source_refs(proof,mandatory,labels,nodes,index):
    """Exact referenced labels of an original compressed/uncompressed proof.

    Saved subproof references introduce no new labels: each saved subproof
    was computed earlier in the same compressed sequence.
    """
    if proof and proof[0]=="(":
        end=proof.index(")")
        table=list(mandatory)+[labels[x] for x in proof[1:end]]
        refs=set();carry=0;saved=0
        for ch in "".join(proof[end+1:]):
            if "U"<=ch<="Y":carry=5*carry+ord(ch)-84
            elif "A"<=ch<="T":
                n=20*carry+ord(ch)-65;carry=0
                if n<len(table):refs.add(table[n])
                elif n>=len(table)+saved:raise ValueError("invalid saved proof reference")
            elif ch=="Z":
                if carry:raise ValueError("unfinished compressed number")
                saved+=1
            else:raise ValueError("unknown compressed proof character")
        if carry:raise ValueError("unfinished compressed proof number")
    else:
        refs={labels[x] for x in proof}
    if any(r>=index for r in refs):raise ValueError("forward source reference")
    return sorted(r for r in refs if nodes[r]["kind"]=="$p")


def missing_context(path,nodes,labels,missing):
    """Recover references for omitted original source theorems, never train on them."""
    text=path.read_text(encoding="utf-8")
    stream=(m[0] for m in TOKENS.finditer(text) if not m[0].startswith("$("))
    prev=None;result={}
    for tok in stream:
        if tok!="$p":prev=tok;continue
        i=labels[prev];stmt=[]
        for x in stream:
            if x=="$=":break
            stmt.append(x)
        proof=[]
        for x in stream:
            if x=="$.":break
            if i in missing:proof.append(x)
        if i in missing:
            if " ".join(stmt)!=nodes[i]["statement"]:raise ValueError("source statement mismatch")
            refs=source_refs(proof,nodes[i]["mandatory"],labels,nodes,i)
            result[i]={"node":i,"label":nodes[i]["label"],"dependencies":refs,
                       "source_proof_sha256":hashlib.sha256(" ".join(proof).encode()).hexdigest()}
        prev=None
    if set(result)!=missing:raise ValueError("missing source context coverage")
    return result


def strongly_connected(adj):
    """Iterative Kosaraju, deterministic on ordered vertices and neighbours."""
    n=len(adj);reverse=[[] for _ in adj]
    for a,targets in enumerate(adj):
        for b in targets:reverse[b].append(a)
    seen=bytearray(n);order=[]
    for start in range(n):
        if seen[start]:continue
        seen[start]=1;stack=[(start,iter(sorted(adj[start])))]
        while stack:
            a,it=stack[-1]
            b=next(it,None)
            if b is None:
                order.append(a);stack.pop()
            elif not seen[b]:
                seen[b]=1;stack.append((b,iter(sorted(adj[b]))))
    components=[];which=[-1]*n
    for start in reversed(order):
        if which[start]!=-1:continue
        cid=len(components);members=[];stack=[start];which[start]=cid
        while stack:
            a=stack.pop();members.append(a)
            for b in reverse[a]:
                if which[b]==-1:which[b]=cid;stack.append(b)
        components.append(sorted(members))
    return components,which


def split_groups(adj,weights,keys):
    comps,which=strongly_connected(adj)
    deps=[set() for _ in comps];reverse=[set() for _ in comps]
    for a,targets in enumerate(adj):
        for b in targets:
            x,y=which[a],which[b]
            if x!=y:deps[x].add(y);reverse[y].add(x)
    priority=[max(keys[g] for g in members) for members in comps]
    indegree=[len(x) for x in deps]
    heap=[(priority[i],i) for i,n in enumerate(indegree) if n==0];heapq.heapify(heap)
    order=[]
    while heap:
        _,i=heapq.heappop(heap);order.append(i)
        for parent in reverse[i]:
            indegree[parent]-=1
            if indegree[parent]==0:heapq.heappush(heap,(priority[parent],parent))
    if len(order)!=len(comps):raise ValueError("condensation cycle")
    cw=[sum(weights[g] for g in members) for members in comps]
    prefix=[0]
    for i in order:prefix.append(prefix[-1]+cw[i])
    total=prefix[-1]
    cuts=[min(range(len(prefix)),key=lambda i:(abs(prefix[i]*100-total*p),i)) for p in (90,95)]
    if cuts[0]>cuts[1]:raise ValueError("cut order")
    assignment={}
    for rank,i in enumerate(order):
        part=0 if rank<cuts[0] else 1 if rank<cuts[1] else 2
        for g in comps[i]:assignment[g]=part
    if any(assignment[a]<assignment[b] for a,targets in enumerate(adj) for b in targets):raise ValueError("dependency crosses into later split")
    return assignment,which,{"components":len(comps),"largest_component_groups":max(map(len,comps),default=0),
        "largest_component_records":max(cw,default=0),"target_percent":[90,5,5],"actual_records":[prefix[cuts[0]],prefix[cuts[1]]-prefix[cuts[0]],total-prefix[cuts[1]]]}


def load_graph(graph,sources):
    summary=json.loads((graph/"summary.json").read_text());data={}
    for name in sorted(sources):
        v=summary["datasets"][name];source=sources[name]
        if git_blob_sha(source)!=v["source_blob_sha"]:raise ValueError("source blob mismatch")
        np=graph/(name+"-nodes.jsonl.gz");gp=graph/(name+"-graph.jsonl.gz")
        if q.digest(np)!=v["nodes_sha256"] or q.digest(gp)!=v["graph_sha256"]:raise ValueError("graph checksum")
        nodes=list(q.rows(np));labels={n["label"]:n["node"] for n in nodes}
        rows={r["node"]:r for r in q.rows(gp)}
        if any(r["partition"] not in ("train","valid","test") for r in rows.values()):
            raise ValueError("official/quarantined Metamath rows must not be repartitioned")
        missing={n["node"] for n in nodes if n["kind"]=="$p"}-rows.keys()
        context=missing_context(source,nodes,labels,missing)
        deps={i:sorted(x for x,_ in r["assertions"] if nodes[x]["kind"]=="$p") for i,r in rows.items()}
        deps.update({i:r["dependencies"] for i,r in context.items()})
        data[name]=(nodes,rows,context,deps)
    return summary,data


def make_groups(data):
    # Exact normalized token identity across both logic databases, stronger
    # than whitespace-only grouping; no claim of logical equivalence.
    ids={};groups={};weights=[];keys=[];members=[]
    for name,(nodes,rows,context,deps) in data.items():
        for i in sorted(deps):
            key=json.dumps(q.tokens({"prover":"metamath","statement":nodes[i]["statement"]}),ensure_ascii=False,separators=(",",":"))
            if key not in ids:
                ids[key]=len(weights);weights.append(0);keys.append(0);members.append([])
            g=ids[key];groups[name,i]=g;weights[g]+=i in rows
            keys[g]=max(keys[g],i*1_000_000//len(nodes))
            members[g].append((name,i))
    adj=[set() for _ in weights]
    for name,(_,_,_,deps) in data.items():
        for i,refs in deps.items():
            g=groups[name,i]
            adj[g].update(groups[name,x] for x in refs if groups[name,x]!=g)
    return groups,adj,weights,keys,members


def build(splits,graph,sources,out,helper,threshold=.85,cap=64):
    out.mkdir(parents=True,exist_ok=False)
    gm,data=load_graph(graph,sources)
    groups,adj,weights,keys,members=make_groups(data)
    partitions,components,split_stats=split_groups(adj,weights,keys)
    assigned={};contexts=[]
    for name,(nodes,rows,context,deps) in data.items():
        for i,r in rows.items():
            g=groups[name,i]
            assigned[r["id"]]={"id":r["id"],"dataset":name,"node":i,"old_partition":r["partition"],"partition":PARTS[partitions[g]],
                "group":g,"component":components[g],"proof_sha256":r["proof_sha256"]}
        for i,r in context.items():
            g=groups[name,i]
            contexts.append(dict(r,dataset=name,partition=PARTS[partitions[g]],group=g,component=components[g],role="source_context_only"))
    print("partition",split_stats,"context",len(contexts),flush=True)
    # Scan exact and near overlap against the new target validation/test.
    codes={};ids=[];evidence=[];matches=set()
    with tempfile.TemporaryDirectory() as temp:
        binary=Path(temp)/"features.bin";hits=Path(temp)/"matches.tsv"
        with binary.open("wb") as f:
            for part,p in q.paths(splits):
                if q.digest(p)!=gm["split_sha256"][p.name]:raise ValueError("source split hash")
                for row in q.rows(p):
                    a=assigned.get(row["id"])
                    if a is None:continue
                    f.write(q.feature_row(row,PARTS.index(a["partition"]),0,codes));ids.append(row["id"])
        if len(set(ids))!=len(assigned) or len(ids)!=len(assigned):raise ValueError("assignment coverage")
        proc=subprocess.run([str(helper.resolve()),str(binary),str(hits),str(threshold),str(cap)],check=True,text=True,stderr=subprocess.PIPE)
        for line in hits.read_text().splitlines():
            a,b,score,method,category=line.split("\t")
            a,b=ids[int(a)],ids[int(b)]
            if category=="evaluation":
                if method=="exact":raise ValueError("exact token overlap after grouped partition")
                matches.add(a)
                evidence.append({"id":a,"matched_id":b,"jaccard":float(score),"method":method})
    print("screen",proc.stderr,flush=True)
    for a in assigned.values():
        a["published"]=a["id"] not in matches
        if a["id"] in matches:a["role"]="near_holdout_context_only"
        else:a["role"]="target"
    write_jsonl(out/"assignments.jsonl.gz",sorted(assigned.values(),key=lambda a:a["id"]))
    write_jsonl(out/"source-context.jsonl.gz",contexts)
    write_jsonl(out/"near-holdout.jsonl.gz",evidence)
    # Materialize actual new train/validation/test records; no context-only rows.
    counts=collections.Counter();by_dataset=collections.defaultdict(collections.Counter)
    writers={};raws={};files=collections.defaultdict(list);shard=collections.Counter();in_shard=collections.Counter()
    def open_writer(part):
        name=f"{part}-{shard[part]:03d}.jsonl.gz"
        raw=(out/name).open("wb");f=gzip.GzipFile(fileobj=raw,mode="wb",mtime=0)
        raws[part]=raw;writers[part]=f;files[part].append(name)
    for part in PARTS:open_writer(part)
    try:
        for _,p in q.paths(splits):
            for row in q.rows(p):
                a=assigned.get(row["id"])
                if not a:continue
                if row["license"]!="CC0-1.0" or row["prover"]!="metamath" or hashlib.sha256(row["proof"].encode()).hexdigest()!=a["proof_sha256"]:raise ValueError("row binding or license")
                if not a["published"]:continue
                part=a["partition"]
                if in_shard[part]>=10000:
                    writers[part].close();raws[part].close()
                    shard[part]+=1;in_shard[part]=0;open_writer(part)
                # Explicit schema: do not include stale old partition metadata.
                record={k:row.get(k) for k in ("id","dataset","prover","theorem_name","statement","proof","license","source","field","num_steps")}
                record["p4_partition"]=part
                record["verification"]="native_metamath"
                writers[part].write((json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n").encode())
                counts[part]+=1;by_dataset[row["dataset"]][part]+=1;in_shard[part]+=1
    finally:
        for part,f in writers.items():f.close();raws[part].close()
    if sum(counts.values())+len(matches)!=len(assigned):raise ValueError("published coverage")
    stats={"policy":"metamath_dependency_ordered_v1","version":"p4.0.0","scope":"Metamath-only alternative partition; P0 and official Benchmarks untouched",
        "graph_summary_sha256":q.digest(graph/"summary.json"),"split_sha256":gm["split_sha256"],"groups":len(groups)-sum(len(m)-1 for m in members),
        "component_statistics":split_stats,"source_context_records":len(contexts),"archive_records":len(assigned),"near_holdout_context_only":len(matches),
        "published_counts":dict(counts),"dataset_counts":{k:dict(v) for k,v in by_dataset.items()},"threshold":threshold,"bucket_cap":cap,"lsh_log":proc.stderr.splitlines(),
        "files":{part:[{"file":name,"sha256":q.digest(out/name)} for name in names] for part,names in files.items()},
        "audit_files":{p:q.digest(out/p) for p in ("assignments.jsonl.gz","source-context.jsonl.gz","near-holdout.jsonl.gz")},
        "license_evidence":{"revision":"e2dd60be005e44d7f2cd549e22eaf711c4c32b04","source_license_blob_sha":"72d05a4dd1d16f55a26915f0df234eb5151afc0a","source_license_url":"https://github.com/metamath/set.mm/blob/e2dd60be005e44d7f2cd549e22eaf711c4c32b04/LICENSE","declaration":"CC0-1.0; pinned set.mm and iset.mm headers also declare CC0"},
        "note":"Dependency order guarantees no recorded train or train-context theorem transitively references a later partition and no validation theorem references test. Source-only and near-hit context rows are not published as target examples. This is library-context isolation, not semantic independence; LSH is approximate. The evaluation split differs from P0 and is not the official benchmark."}
    (out/"summary.json").write_text(json.dumps(stats,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:stats[k] for k in ("component_statistics","published_counts","near_holdout_context_only","dataset_counts")},indent=2),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","graph","setmm","isetmm","out","helper"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();build(a.splits,a.graph,{"setmm":a.setmm,"isetmm":a.isetmm},a.out,a.helper)
