"""Recover omissions in the cross-run artifact listing via exact names."""
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import hashlib, time, os, requests

url="https://api.github.com/repos/JUNNYOfficial/New-Mode-Math/actions"
headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"]}
def fetch(endpoint,params=None):
    for n in range(4):
        try:
            res=requests.get(url+endpoint,params=params,headers=headers,timeout=60)
            if res.status_code==200:
                return res
            if res.status_code<500:
                raise ValueError(f"GitHub HTTP {res.status_code}")
        except (requests.Timeout,requests.ConnectionError):
            pass
        time.sleep(2**n)
    raise ValueError("artifact request failed")

for i in [*range(481),"total"]:
    if i in (258,320):
        continue
    name=f"full-native-summary-{i}"
    dest=Path("reports")/name
    required=["summary.json"] if i=="total" else ["summary.json","bindings.jsonl"]
    if all((dest/f).is_file() for f in required):
        continue
    print("Recovering",name,flush=True)
    item,=fetch("/runs/52008058647/artifacts",{"name":name}).json()["artifacts"]
    if item["name"]!=name or item["expired"] or item["size_in_bytes"]>30000000:
        raise ValueError(name)
    data=fetch(f"/artifacts/{item['id']}/zip").content
    if "sha256:"+hashlib.sha256(data).hexdigest()!=item["digest"]:
        raise ValueError("artifact hash mismatch")
    dest.mkdir(parents=True,exist_ok=True)
    with ZipFile(BytesIO(data)) as z:
        for filename in required:
            if z.getinfo(filename).file_size>100000000:
                raise ValueError("oversized file")
            (dest/filename).write_bytes(z.read(filename))
