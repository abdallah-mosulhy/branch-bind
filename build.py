"""Generate the offline viewer and release files from local sources."""

import argparse
import json
import zipfile
from pathlib import Path

from branch_bind import demo

ROOT = Path(__file__).resolve().parent


def page():
    css = (ROOT / "page.css").read_text(encoding="utf8")
    script = (ROOT / "viewer.js").read_text(encoding="utf8")
    fixture = json.dumps(demo(), separators=(",", ":")).replace("<", r"\u003c")
    if script.count("/*DEMO*/ null") != 1:
        raise ValueError("Missing example marker")
    src = (ROOT / "page.html").read_text(encoding="utf8")
    return src.replace("/*STYLE*/", css).replace(
        "/*SCRIPT*/", script.replace("/*DEMO*/ null", fixture)
    )


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--check", action="store_true")
    args.add_argument("--pack", action="store_true")
    flags = args.parse_args()
    data = page().encode("utf8")
    index = ROOT / "index.html"
    if flags.check:
        if index.read_bytes() != data:
            raise SystemExit("Regenerate index.html")
    else:
        index.write_bytes(data)
    if flags.pack:
        dest = ROOT / "dist"
        dest.mkdir(exist_ok=True)
        (dest / "branch-bind.html").write_bytes(data)
        with zipfile.ZipFile(
            dest / "branch-bind-skill.zip", "w", zipfile.ZIP_DEFLATED
        ) as archive:
            for name in ["branch_bind.py", "SKILL.md", "LICENSE"]:
                archive.write(ROOT / name, "branch-bind/" + name)


if __name__ == "__main__":
    main()
