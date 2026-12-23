"""Audit published P1 masks and match evidence against the P0 split files."""
import argparse,collections,gzip,json
from pathlib import Path
from . import corpus_quality as q

def audit(root,quality):
    meta=json.loads((quality/"summary.json").read_text())
    index={}
    counts=collections.Counter()
    for part,p in q.paths(root):
        m=meta["sources"][p.name]
        masks=gzip.decompress((quality/(p.name+".mask.gz")).read_bytes())
        assert q.digest(p)==m["sha256"]
        assert q.digest(quality/(p.name+".mask.gz"))==m["mask_sha256"]
        assert len(masks)==m["count"]
        n=0
        for n,row in enumerate(q.rows(p),1):
            assert row["id"] not in index
            mask=masks[n-1]
            index[row["id"]]=(part,mask,row["prover"])
            if part==0:
                for view in q.VIEWS:
                    counts[view]+=q.included(view,mask)
        assert n==len(masks)
    assert len(index)==meta["counts"]["total"]["records"]
    for view,n in counts.items():
        assert n==meta["counts"]["total"]["view:"+view]
    for row in json.loads(q.MANIFEST.read_text())["missing_from_cleaned_corpus"]:
        index.setdefault(row["id"],(3 if row["benchmark_split"]=="valid" else 4,0,row["prover"]))
    assert q.digest(quality/"matches.tsv.gz")==meta["matches_sha256"]
    hits=collections.Counter()
    target=collections.Counter()
    with gzip.open(quality/"matches.tsv.gz","rt") as f:
        assert next(f).strip()=="id\tmatched_id\tjaccard\tmethod\tcategory"
        for line in f:
            a,b,score,method,cat=line.rstrip().split("\t")
            part,mask,prover=index[a]; dest,_,other=index[b]
            assert a!=b and part==0
            assert float(score)>=meta["threshold"]
            if cat=="evaluation":
                assert dest in (1,2,3,4) and mask&q.EVAL
                target[q.PARTS[dest]]+=1
            else:
                assert dest==0 and prover==other and mask&(q.EXACT_PEER if method=="exact" else q.NEAR_PEER)
            hits[cat+"_"+method]+=1
    assert dict(hits)==meta["match_counts"]
    print("all rows, masks, match IDs, view counts:", dict(counts),dict(hits),dict(target))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--splits",type=Path,required=True)
    p.add_argument("--quality",type=Path,required=True)
    a=p.parse_args()
    audit(a.splits,a.quality)
