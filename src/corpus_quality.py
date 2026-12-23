"""P1: deterministic textual overlap audit and quality-filtered training views."""
from __future__ import annotations
import argparse
import collections
import functools
import gzip
import hashlib
import json
import re
import struct
import subprocess
import tempfile
from pathlib import Path
from .benchmark import benchmark_key, MANIFEST

PARTS = ("train", "valid", "test", "benchmark_valid", "benchmark_test", "quarantine")
# Byte mask flags: the published split row order is bound by SHA256.
FORMAL, DECLARED, TRACE, VERIFIED, EVAL, EXACT_PEER, NEAR_PEER, PLACEHOLDER = (1 << i for i in range(8))
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\\<[^>]+>|<->|<=>|:=|->|=>|<=|>=|!=|/\\|\\/|\w+|[^\w\s]')
GUARD = re.compile(r'\d|^(?:[=≠≤≥<>¬∧∨↔→∀∃+*/^−-]|:=|->|=>|<=|>=|!=|<->|<=>|/\\|\\/|\\<[^>]+>)$')
HOLE = re.compile(r'\b(?:sorry|admit|Admitted|Abort|oops|cheat)\b')
AMBIG = re.compile(r'\b(?:or|and/or|per entry|review|mixed)\b', re.I)
VIEWS = ("clean", "near_dedup", "verified", "all_formal")

def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)

def paths(root):
    return [(i, p) for i, part in enumerate(PARTS)
            for p in sorted(root.glob(part + ("-*.jsonl.gz" if part in ("train", "quarantine") else ".jsonl.gz")))]

def digest(path):
    with path.open("rb") as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()

def tokens(row):
    # Only remove declaration names where the P0 normalization is defined.
    return TOKEN.findall(benchmark_key(row)[1])

@functools.lru_cache(maxsize=180000)
def shingle(a, b, c):
    return int.from_bytes(hashlib.blake2b(json.dumps([a,b,c], ensure_ascii=False).encode(),digest_size=8).digest(),"little")

def feature_row(row, part, rank, codes):
    t = tokens(row)
    if not t:
        raise ValueError(f"empty tokens: {row['id']}")
    exact = hashlib.blake2b(json.dumps(t,ensure_ascii=False).encode(),digest_size=16).digest()
    guard = int.from_bytes(hashlib.blake2b(json.dumps([x for x in t if GUARD.search(x)],ensure_ascii=False).encode(),digest_size=8).digest(),"little")
    shingles = sorted({shingle(*x) for x in zip(t,t[1:],t[2:])})
    prover = row["prover"]
    fam = "lean" if prover in ("lean3","lean4") else prover
    for key in (prover,fam):
        if key not in codes:
            codes[key] = len(codes)
    return struct.pack("<BBBBI16sQ",codes[fam],codes[prover],part,rank,len(shingles),exact,guard) + struct.pack(f"<{len(shingles)}Q",*shingles)

def license_state(row):
    lic = (row.get("license") or "").strip()
    if not lic or lic.lower() in ("unknown","none","noassertion","n/a"):
        return "unknown"
    return "ambiguous" if AMBIG.search(lic) else "declared"

def attributes(row, verification):
    proof = row.get("proof")
    informal = row["dataset"] in ("naturalproofs","proofnet")
    formal = isinstance(proof,str) and bool(proof.strip()) and not informal
    source = row.get("source") or {}
    trace = isinstance(source,dict) and bool(source.get("file") or source.get("repo") or source.get("source_url") or source.get("theorem_id"))
    licence = license_state(row)
    status = verification.get(row["id"]) or ("informal_proof" if informal else "not_compiled_missing_environment_or_context" if formal else "no_proof")
    verified = status in ("verified","verified_core")
    placeholder = formal and row["prover"] != "metamath" and bool(HOLE.search(proof))
    mask = (FORMAL if formal else 0) | (DECLARED if licence == "declared" else 0) | (TRACE if trace else 0) | (VERIFIED if verified else 0) | (PLACEHOLDER if placeholder else 0)
    return mask, status, licence

def included(view, mask):
    if not mask & FORMAL or mask & (EVAL | PLACEHOLDER):
        return False
    if view == "all_formal":
        return True
    if view == "verified":
        return bool(mask & VERIFIED) and not mask & EXACT_PEER
    if mask & (DECLARED | TRACE) != (DECLARED | TRACE) or mask & EXACT_PEER:
        return False
    return view == "clean" or not mask & NEAR_PEER

def build(splits, verification_dir, out, helper, threshold, cap):
    out.mkdir(parents=True,exist_ok=False)
    verified = {}
    verification_hashes = {}
    for p in (verification_dir/"setmm/records.jsonl.gz",verification_dir/"isetmm/records.jsonl.gz",verification_dir/"lean-core.jsonl.gz"):
        verification_hashes[str(p.relative_to(verification_dir))] = digest(p)
        for row in rows(p):
            if row["id"] in verified:
                raise ValueError("duplicate verification id")
            verified[row["id"]] = row["status"]
    sources = paths(splits)
    if {i for i,_ in sources} != set(range(len(PARTS))):
        raise ValueError("all six source partitions required")
    seen = set()
    ids = []
    codes = {}
    stats = collections.defaultdict(collections.Counter)
    sources_meta = {}
    with tempfile.TemporaryDirectory() as temp:
        binary = Path(temp)/"features.bin"
        matches_path = Path(temp)/"matches.tsv"
        with binary.open("wb") as f:
            for part,p in sources:
                n=0
                for row in rows(p):
                    key=row["id"]
                    if key in seen:
                        raise ValueError(f"duplicate ID: {key}")
                    seen.add(key); n+=1
                    if part==5: continue
                    mask,_,_=attributes(row,verified)
                    rank = 8*bool(mask&VERIFIED)+4*bool(mask&FORMAL and not mask&PLACEHOLDER)+2*bool(mask&DECLARED)+bool(mask&TRACE)
                    f.write(feature_row(row,part,rank,codes))
                    ids.append(key)
                sources_meta[p.name]={"sha256":digest(p),"count":n,"partition":PARTS[part]}
                print("features",p.name,n,flush=True)
            if set(verified)-seen:
                raise ValueError("verification IDs absent from splits")
            for row in json.loads(MANIFEST.read_text())["missing_from_cleaned_corpus"]:
                if row["id"] not in seen:
                    f.write(feature_row(row,3 if row["benchmark_split"]=="valid" else 4,0,codes))
                    ids.append(row["id"])
        del seen
        proc=subprocess.run([str(helper.resolve()),str(binary),str(matches_path),str(threshold),str(cap)],check=True,text=True,stderr=subprocess.PIPE)
        print(proc.stderr,flush=True)
        hits=collections.defaultdict(int)
        evidence=collections.Counter()
        with matches_path.open() as f, (out/"matches.tsv.gz").open("wb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
            gz.write(b"id\tmatched_id\tjaccard\tmethod\tcategory\n")
            for line in f:
                a,b,score,method,category=line.rstrip().split("\t")
                a,b=int(a),int(b)
                flag=EVAL if category=="evaluation" else EXACT_PEER if method=="exact" else NEAR_PEER
                hits[a]|=flag
                evidence[f"{category}_{method}"]+=1
                gz.write(f"{ids[a]}\t{ids[b]}\t{score}\t{method}\t{category}\n".encode())
        ordinal=0
        for part,p in sources:
            masks=bytearray()
            for row in rows(p):
                mask,status,lic=attributes(row,verified)
                if part!=5:
                    assert ids[ordinal]==row["id"]
                    mask |= hits.get(ordinal,0)
                    ordinal+=1
                masks.append(mask)
                for group in ("total","split:"+PARTS[part],"dataset:"+row["dataset"]):
                    s=stats[group]
                    s["records"]+=1
                    s["verification:"+status]+=1
                    s["license:"+lic]+=1
                    for flag,name in ((FORMAL,"formal"),(TRACE,"trace"),(PLACEHOLDER,"placeholder"),(EVAL,"evaluation_overlap"),(EXACT_PEER,"exact_peer"),(NEAR_PEER,"near_peer")):
                        if mask&flag: s[name]+=1
                    if part==0:
                        for view in VIEWS:
                            if included(view,mask): s["view:"+view]+=1
            mask_path=out/(p.name+".mask.gz")
            with mask_path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
                gz.write(masks)
            sources_meta[p.name]["mask_sha256"]=digest(mask_path)
            assert len(masks)==sources_meta[p.name]["count"]
    summary={"policy":"textual_overlap_quality_v1","threshold":threshold,"bucket_cap":cap,"helper_log":proc.stderr.strip().splitlines(),
             "match_counts":dict(evidence),"verification_sha256":verification_hashes,"benchmark_manifest_sha256":digest(MANIFEST),"sources":sources_meta,"matches_sha256":digest(out/"matches.tsv.gz"),
             "counts":{k:dict(v) for k,v in sorted(stats.items())}}
    (out/"summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
    print(json.dumps(summary["counts"]["total"],indent=2))

def export(splits, quality, out, view):
    meta=json.loads((quality/"summary.json").read_text())
    out.mkdir(parents=True,exist_ok=False)
    for name, info in sorted(meta["sources"].items()):
        if info["partition"]!="train": continue
        p=splits/name; side=quality/(name+".mask.gz")
        if digest(p)!=info["sha256"] or digest(side)!=info["mask_sha256"]:
            raise ValueError(f"source or mask checksum mismatch: {name}")
        masks=gzip.decompress(side.read_bytes())
        if len(masks)!=info["count"]: raise ValueError("mask length mismatch")
        n=0
        with (out/name).open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",mtime=0) as gz:
            for n,row in enumerate(rows(p),1):
                if included(view,masks[n-1]):
                    gz.write((json.dumps(row,ensure_ascii=False)+"\n").encode())
        if n!=len(masks): raise ValueError("source length mismatch")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build")
    b.add_argument("--splits",type=Path,required=True)
    b.add_argument("--verification",type=Path,required=True)
    b.add_argument("--out",type=Path,required=True)
    b.add_argument("--helper",type=Path,required=True)
    b.add_argument("--threshold",type=float,default=.85)
    b.add_argument("--bucket-cap",type=int,default=64)
    e=sub.add_parser("export")
    e.add_argument("--splits",type=Path,required=True)
    e.add_argument("--quality",type=Path,required=True)
    e.add_argument("--out",type=Path,required=True)
    e.add_argument("--view",choices=VIEWS,required=True)
    a=p.parse_args()
    if a.command=="build": build(a.splits,a.verification,a.out,a.helper,a.threshold,a.bucket_cap)
    else: export(a.splits,a.quality,a.out,a.view)

if __name__=="__main__": main()
