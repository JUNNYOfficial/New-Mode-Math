"""P4 lexical dependency candidates for Lean, Coq and Isabelle; not certified edges."""
from __future__ import annotations
import argparse
import collections
import json
import re
from pathlib import Path
from . import corpus_quality as q
from .metamath_graph import write_jsonl

PROVERS={"lean3","lean4","coq","isabelle"}
IDENT=re.compile(r"[A-Za-z_][A-Za-z0-9_'.]*")
STRIP=re.compile(r'/-.*?-/|--[^\n]*|\(\*.*?\*\)|"(?:\\.|[^"\\])*"|‹.*?›',re.S)
TACTICS=set("by simp simpa exact apply rw rewrite intro intros refine cases induction constructor reflexivity assumption trivial auto blast fastforce metis qed done proof have show from using unfolding subst simpl split destruct inversion unfold decide omega ring first all_goals".split())

def file_key(row):
    src=row.get("source") or {}
    path=src.get("file")
    if not isinstance(path,str) or not path:return None
    return (row["dataset"],row["prover"],src.get("repo") or "",src.get("commit") or "",src.get("symbolic_name") or "",path)

def name_of(row):
    name=row.get("theorem_name") or ""
    return name if IDENT.fullmatch(name) and name not in TACTICS and len(name)>2 else None

def build(splits,quality,p4,graph,out):
    out.mkdir(parents=True,exist_ok=False)
    meta=json.loads((quality/"summary.json").read_text())
    names={};ambiguous=set();source_parts={}
    def eligible():
        for part,p in q.paths(splits):
            if part>=3:continue
            if q.digest(p)!=meta["sources"][p.name]["sha256"]:raise ValueError("split hash")
            for row in q.rows(p):
                if row["prover"] not in PROVERS or not row.get("proof") or row["dataset"] in ("proofnet","naturalproofs"):continue
                if q.HOLE.search(row["proof"]):continue
                key=file_key(row);name=name_of(row)
                if key and name:yield part,row,key,name
    for part,row,key,name in eligible():
        k=key+(name,)
        if k in names:ambiguous.add(k)
        else:names[k]=row["id"];source_parts[row["id"]]=q.PARTS[part]
    counts=collections.Counter();pair_counts=collections.Counter()
    def candidates():
        for part,row,key,name in eligible():
            proof=STRIP.sub(" ",row["proof"])
            refs=[]
            for label in sorted(set(IDENT.findall(proof))-TACTICS):
                k=key+(label,)
                if k in ambiguous:continue
                dest=names.get(k)
                if dest and dest!=row["id"]:
                    refs.append({"label":label,"id":dest,"partition":source_parts[dest]})
            if refs:
                counts[row["prover"]]+=1;pair_counts[row["prover"]]+=len(refs)
                yield {"id":row["id"],"prover":row["prover"],"dataset":row["dataset"],"partition":q.PARTS[part],"status":"unverified_same_file_identifier_mention","references":refs}
    write_jsonl(out/"same-file-candidates.jsonl.gz",candidates())
    # Independent native verification of identical labels/statements across ZFC
    # and intuitionistic databases, not cross-prover semantic equivalence.
    assignments={a["id"]:a for a in q.rows(p4/"assignments.jsonl.gz")}
    tables={}
    for dataset in ("setmm","isetmm"):
        nodes=list(q.rows(graph/(dataset+"-nodes.jsonl.gz")))
        table={}
        for r in q.rows(graph/(dataset+"-graph.jsonl.gz")):
            n=nodes[r["node"]];table[(n["label"],n["statement"])]=r["id"]
        tables[dataset]=table
    n_pairs=collections.Counter()
    def aligned():
        for k in sorted(tables["setmm"].keys()&tables["isetmm"].keys()):
            a,b=[tables[d][k] for d in ("setmm","isetmm")]
            x,y=assignments[a],assignments[b]
            if x["partition"]!=y["partition"]:raise ValueError("aligned statement split")
            n_pairs[x["partition"]]+=1
            yield {"setmm_id":a,"isetmm_id":b,"label":k[0],"partition":x["partition"],"both_native_verified":True,
                   "both_published":x["published"] and y["published"],"status":"identical_statement_separately_proved_not_semantic_equivalence"}
    write_jsonl(out/"native-metamath-pairs.jsonl.gz",aligned())
    result={"policy":"lexical_same_file_review_v1","candidate_records":dict(counts),"candidate_edges":dict(pair_counts),"ambiguous_names":len(ambiguous),
        "native_metamath_pair_counts":dict(n_pairs),"p4_summary_sha256":q.digest(p4/"summary.json"),"quality_sha256":q.digest(quality/"summary.json"),
        "files":{name:q.digest(out/name) for name in ("same-file-candidates.jsonl.gz","native-metamath-pairs.jsonl.gz")},
        "note":"Same-file mentions are neither parsed references nor verified dependencies; shadowing, nested comments and tactics can yield errors; scope is incomplete. Native Metamath pairs have equal label and statement independently verified in different foundations; this does not establish cross-prover equivalence. Audit files, not training pairs."}
    (out/"summary.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps(result,indent=2),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("splits","quality","p4","graph","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();build(a.splits,a.quality,a.p4,a.graph,a.out)
