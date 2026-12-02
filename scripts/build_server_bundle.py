"""Package only the server, its pinned dependencies, and built public website."""

from __future__ import annotations

import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist" / "Ankit_Roy_Print_Hub_Server.zip"
PUBLIC = ROOT / "web" / "out"


def main() -> None:
    if not (PUBLIC / "index.html").is_file():
        raise SystemExit("Build the web frontend first: cd web; npm ci; npm run build")

    files = [
        ROOT / "run_server.py",
        ROOT / "requirements.txt",
        ROOT / "requirements-server.txt",
    ]
    files.extend((ROOT / "server").rglob("*.py"))
    files.extend(path for path in PUBLIC.rglob("*") if path.is_file())
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.write(path, path.relative_to(ROOT).as_posix())

    digest = hashlib.sha256(OUTPUT.read_bytes()).hexdigest()
    print(f"Bundle: {OUTPUT}")
    print(f"Files: {len(files)}")
    print(f"SHA-256: {digest}")


if __name__ == "__main__":
    main()
