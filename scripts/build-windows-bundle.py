"""Build a Git-free Windows installer bundle from one exact source revision."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Path to the bundle ZIP")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    paths = (
        "README.md",
        "docs/clients.md",
        "tests/__init__.py",
        "tests/e2e/__init__.py",
        "tests/e2e/licensed.py",
        "tests/e2e/wire.py",
        "tests/e2e/README.md",
        "pyproject.toml",
        "uv.lock",
        "src",
        "scripts/install-windows.ps1",
        "scripts/Install-PowerFactoryMCP.cmd",
    )
    archive = subprocess.check_output(
        ["git", "archive", "--format=zip", commit, *paths], cwd=root
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(io.BytesIO(archive)) as source, ZipFile(args.output, "w") as bundle:
        for item in source.infolist():
            if item.is_dir():
                continue
            data = source.read(item)
            if item.filename == "scripts/Install-PowerFactoryMCP.cmd":
                item.filename = "Install-PowerFactoryMCP.cmd"
                data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            bundle.writestr(item, data, ZIP_DEFLATED)
        manifest = {"schema_version": "powerfactory-mcp-bundle/v1", "commit": commit}
        bundle.writestr(ZipInfo("powerfactory-mcp-release.json"), json.dumps(manifest) + "\n", ZIP_DEFLATED)

    sha256 = hashlib.sha256(args.output.read_bytes()).hexdigest()
    args.output.with_suffix(".zip.sha256").write_text(
        f"{sha256}  {args.output.name}\n", encoding="ascii"
    )


if __name__ == "__main__":
    main()
