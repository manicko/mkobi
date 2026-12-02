"""Write (or refresh) each step's sha256 manifest over its evidence artifacts."""

import hashlib
import json
from pathlib import Path

ROOT = Path(r"C:\py_dev\mkobi\.ai\tmp\pipeline01-evidence")


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


summary = []
for directory in sorted(item for item in ROOT.iterdir() if item.is_dir()):
    entries = {}
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.name == "manifest.json":
            continue
        entries[path.relative_to(directory).as_posix()] = {
            "sha256": sha256(path),
            "size": path.stat().st_size,
        }
    (directory / "manifest.json").write_text(
        json.dumps(entries, indent=2, sort_keys=True), encoding="utf-8"
    )
    total = sum(entry["size"] for entry in entries.values())
    summary.append(
        {"step": directory.name, "files": len(entries), "bytes": total}
    )

print(json.dumps(summary, indent=2))
print("total bytes", sum(item["bytes"] for item in summary))
