"""Take the newest monthly TinyTeX, with the checksums GitHub gives for it, into src/opentex/data/tinytex.json."""

import json
import urllib.request
from pathlib import Path

path = Path(__file__).resolve().parent.parent / "src" / "opentex" / "data" / "tinytex.json"
data = json.loads(path.read_text(encoding="utf-8"))
with urllib.request.urlopen("https://api.github.com/repos/rstudio/tinytex-releases/releases/latest", timeout=30) as r:
    release = json.load(r)
version = release["tag_name"]
if version != data["version"]:
    files = {a["name"]: a for a in release["assets"]}
    for old in data["assets"].values():
        new = files[old["name"].replace(data["version"], version)]
        old.update(name=new["name"], size=new["size"], sha256=new["digest"].removeprefix("sha256:"))
    data["version"] = version
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
print(version)
