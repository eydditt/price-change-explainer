"""Check the staged source and optional staged installer contents before release."""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET = re.compile(rb"(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
FORBIDDEN = {".data", ".venv", "backups", "build", "dist", "capstone1_student", "settings.json"}
FORBIDDEN_SUFFIXES = {".exe", ".msi", ".sqlite", ".db", ".rar", ".zip", ".tar", ".key", ".pem"}
SAMPLE_SUFFIXES = {".txt", ".csv", ".xlsx", ".py", ".md"}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--installer", action="store_true")
    args = parser.parse_args()
    tracked = [path for path in git("ls-files", "-z").decode().split("\0") if path]
    if not tracked:
        raise SystemExit("No release source is staged.")
    sample = {}
    for name in tracked:
        path = Path(name)
        parts = {part.casefold() for part in path.parts}
        if (parts & FORBIDDEN or path.suffix.casefold() in FORBIDDEN_SUFFIXES
                or (path.name.startswith(".env") and name != ".env.example")):
            raise SystemExit(f"Unexpected private or generated file: {name}")
        blob = git("show", f":{name}")
        if SECRET.search(blob):
            raise SystemExit(f"Possible secret in staged file: {name}")
        if name.startswith("sample_data/") and path.suffix in SAMPLE_SUFFIXES:
            sample[name] = blob
        elif parts & {"exports", "company_files"} or path.suffix == ".xlsx":
            raise SystemExit(f"Unexpected source data: {name}")

    print(f"Checked {len(tracked)} staged source files.")
    if args.installer:
        bundled = ROOT / "dist/PriceChangeExplainer/_internal"
        build_root = bundled / "sample_data"
        actual = {
            path.relative_to(bundled).as_posix(): path.read_bytes()
            for path in build_root.rglob("*") if path.is_file()
        }
        if actual != sample:
            raise SystemExit("Packaged sample differs from staged sample.")
        for path in bundled.rglob("*"):
            if path.is_file() and (
                path.name.startswith(".env")
                or path.name.casefold() == "settings.json"
                or (path.suffix == ".xlsx" and build_root not in path.parents)
            ):
                raise SystemExit(f"Unexpected bundled file: {path.relative_to(bundled)}")
        alias_file = "config/vendor_aliases.csv"
        if (bundled / alias_file).read_bytes() != git("show", f":{alias_file}"):
            raise SystemExit("Packaged alias file differs from staged source.")
        asset = ROOT / "installer/output/PriceChangeExplainer-Setup-1.0.0.exe"
        with asset.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        expected = asset.with_suffix(".exe.sha256").read_text().split()[0]
        if digest != expected:
            raise SystemExit("Installer checksum does not match.")
        print(f"Packaged sample matched staged files. Installer SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
