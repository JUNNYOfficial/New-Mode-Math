"""Prepare a versioned HF release from the pinned archive and partial audit."""
import gzip, json, hashlib, os, shutil, sys
from pathlib import Path
from collections import Counter
import pyarrow as pa
import pyarrow.parquet as pq
from src.native_lean_rollout import load_plan, expected_identity, PREFIX, PIN
from src.check_question_views import check

D = Path("data/second-pass")
OUT = Path("release")
folder = OUT / "lean-audit-52008058647"
counts = {}
def require(condition, message):
    if not condition:
        raise ValueError(message)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    return json.loads(p.read_text())
def save(name, obj):
    (folder/name).write_text(json.dumps(obj, indent=2, sort_keys=True)+"\n")
def export(name, rows, size, schema=None):
    require(len(rows)==size, name)
    table = pa.Table.from_pylist(rows, schema=schema)
    p=folder/(name+".parquet")
    pq.write_table(table,p,compression="zstd",row_group_size=4096)
    require(pq.read_table(p).equals(table), "roundtrip "+name)
    counts[name]=size
    print(name,size,sha(p),flush=True)

def questions():
    q=D/"questions-v2"
    require(check(q,True)==175321, "refined questions")
    manifest=read(q/"manifest.json")
    train=[]
    for name in sorted(manifest["shards"]):
        with gzip.open(q/name,"rt") as f:
            for line in f:
                r=json.loads(line)
                require(r["dataset"] in ("mathlib","mathlib4") and r["license"]=="Apache-2.0" and r["proof_status"]=="present_unverified",r["id"])
                train.append(dict(id=r["id"],statement=r["statement"],prover=r["prover"],dataset=r["dataset"],source_file=r["source"]["file"],proof_status=r["proof_status"],license=r["license"]))
    require(len({r["id"] for r in train})==175321, "question IDs")
    export("questions",train,175321)
    put=D/"putnambench"/"putnambench-lean4.jsonl.gz"
    require(sha(put)==manifest["inputs"]["putnam"],"evaluation checksum")
    with gzip.open(put,"rt") as f:
        rows=[json.loads(l) for l in f]
    require(len({r["id"] for r in rows})==672 and all(r["partition"]=="evaluation" and r["proof"] is None and r["license"]=="Apache-2.0" for r in rows),"evaluation set")
    for r in rows:
        del r["proof"]
    export("putnambench",rows,672)
    save("questions-manifest.json",manifest)
    save("structural-summary.json",read(D/"audit/summary.json"))
    shutil.copyfile(D/"putnambench/LICENSE.txt",folder/"PutnamBench-LICENSE.txt")

def build_native():
    groups, shards, digest=load_plan(Path("candidate/mathlib4.jsonl.gz"))
    require(len(shards)==481 and len(groups)==7683, "archive plan")
    identity=expected_identity(digest)
    total=read(Path("reports/full-native-summary-total/summary.json"))
    require(total["missing_shards"]==[258,320] and total["complete"] is False and total["standalone_replay"] is False,"audit scope")
    bound,modules,index=[],[],[]
    totals=Counter()
    for i,files in enumerate(shards):
        d=Path("reports")/f"full-native-summary-{i}"
        missing=i in total["missing_shards"]
        if missing:
            require(not d.exists(),"unexpected report")
            receipts={};by_id={}
        else:
            rep=read(d/"summary.json")
            require(rep["shards"]==[i] and rep["standalone_replay"] is False and all(rep[k]==v for k,v in identity.items()),f"identity {i}")
            require([m["file"] for m in rep["modules"]]==files, "module list")
            receipts={m["file"]:m for m in rep["modules"]}
            bp=d/"bindings.jsonl"
            require(sha(bp)==rep["bindings_sha256"],"bindings integrity")
            with bp.open() as f:
                by_id={b["id"]:b for b in map(json.loads,f)}
            require(len(by_id)==rep["bound_rows"],"binding count")
            for k in ("bound_rows","unbound_rows","unaudited_rows","term_only_bound","candidate_rows_selected","proof_constant_edges","type_constant_edges"):
                totals[k]+=rep[k]
        for file in files:
            m=receipts.get(file)
            ok=bool(m and m["status"]=="completed")
            reason="elan_http_503" if missing else ("completed" if ok else ("timeout" if "timed out" in (m.get("module_failure") or "") else "failed_or_missing"))
            nb=0
            for r in groups[file]:
                b=by_id.pop(r["id"],None)
                status="bound" if b else "unbound" if ok else "unaudited"
                index.append(dict(id=r["id"],source_file=file,shard=i,status=status,module_status=reason))
                if b:
                    require(ok and b["source_file"]==PREFIX+file and b["source_sha256"]==m["source_sha256"] and b["standalone_script_replayed"] is False and r["license"]=="Apache-2.0","binding context")
                    for key in ("statement","proof"):
                        require(hashlib.sha256(r[key].encode()).hexdigest()==b[key+"_sha256"],key)
                    bound.append(dict(**b, statement=r["statement"],proof=r["proof"],license=r["license"]))
                    nb+=1
            if m:
                require(len(groups[file])==m["candidate_rows"] and nb==m["bound"],file)
            modules.append(dict(source_file=file,shard=i,status=reason,candidates=len(groups[file]),bound=nb,term_only_bound=m.get("term_only_bound",0) if m else 0))
        require(not by_id, "orphan bindings")
    require(all(total[k]==v for k,v in totals.items()),"aggregate mismatch")
    status=Counter(r["status"] for r in index)
    require(status==dict(bound=98418,unbound=88169,unaudited=6027),"row accounting")
    require(sum(m["term_only_bound"] for m in modules)==40834,"term total")
    require(sum(m["status"]=="completed" for m in modules)==7522,"module count")
    for k in ("type","proof"):
        require(sum(len(r[k+"_constants"]) for r in bound)==total[k+"_constant_edges"],"constant references")
    export("bound",bound,98418)
    export("coverage",index,192614)
    export("modules",modules,7683)
    save("native-audit.json",dict(run=52008058647,conclusion="failure",identity=identity,reported=total,archive_counts=status,module_counts=Counter(m["status"] for m in modules),standalone_replay=False))

def attribution():
    with (folder/"ATTRIBUTION.txt").open("w") as f:
        print("Adapted extracts. Original comments, context and formatting may differ. See the dataset card for modifications.",file=f)
        for lib in ("mathlib","mathlib4"):
            root=Path("upstream")/lib
            shutil.copyfile(root/"LICENSE",folder/(lib+"-LICENSE.txt"))
            if (root/"NOTICE").is_file():
                shutil.copyfile(root/"NOTICE",folder/(lib+"-NOTICE.txt"))
            for p in sorted((root/("src" if lib=="mathlib" else "Mathlib")).rglob("*.lean")):
                with p.open(encoding="utf8") as src:
                    head=src.read(4096).lstrip()
                if head.startswith("/-") and "-/" in head:
                    note=head.split("-/",1)[0]
                    if "copyright" in note.lower() or "authors:" in note.lower():
                        print(p.relative_to("upstream"),note[2:].strip(),sep="\n",end="\n\n",file=f)
if __name__=="__main__":
    folder.mkdir(parents=True,exist_ok=False)
    questions()
    build_native()
    attribution()
    shutil.copyfile(".github/lean-release/card.md",OUT/"README.md")
    save("manifest.json",dict(rows=counts,files={p.name:sha(p) for p in sorted(folder.iterdir())},source_commit="97a628f069f4ce0c7977dd46de3e43c3aba5a990",release_commit=os.environ["GITHUB_SHA"]))
