#!/usr/bin/env python3
"""Keep library-upload's copy of the linters and parsers identical to the ones in this folder.

The ones here (rails-template's 4-SYSTEM/scripts/) are the originals. Run this in rails-template after changing one:

    python 4-SYSTEM/scripts/copy-tools.py                                  # what differs (exit code 1 if anything does)
    python 4-SYSTEM/scripts/copy-tools.py --write                          # renew the copy
    python 4-SYSTEM/scripts/copy-tools.py --write --library ../Webuddhist-Skills   # and the one in the skill library

It is not for a vault: a vault's own linters and parsers may be older or changed for its texts, and the skill's copy has
to stay generic. So --write only works in rails-template.
"""
import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT = HERE.parents[1]
TOOLS = ("linter-root-text", "linter-commentary", "linter-audio", "parser-root-text", "parser-commentary")
SKIP = ("output", "__pycache__", ".env")


def files(folder):
    """{relative path: bytes, with \\n line ends} of a tool, without its output."""
    return {p.relative_to(folder).as_posix(): p.read_bytes().replace(b"\r\n", b"\n") for p in sorted(folder.rglob("*"))
            if p.is_file() and not any(part in SKIP for part in p.relative_to(folder).parts)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="renew the copy (only in rails-template)")
    ap.add_argument("--library", help="a checkout of the skill library, whose copy is checked or renewed too")
    a = ap.parse_args()
    if a.write and VAULT.name != "rails-template":
        sys.exit("--write is only for rails-template: this vault's linters and parsers may not be the generic ones. "
                 "To update the skill, copy its whole folder from rails-template.")
    targets = [VAULT / "4-SYSTEM" / "Skills" / "library-upload" / "scripts" / "tools"]
    if a.library:
        targets.append(Path(a.library).resolve() / "rails" / "library-upload" / "scripts" / "tools")
    different = 0
    for target in targets:
        if not target.parent.is_dir():
            sys.exit(f"no library-upload skill at {target.parents[1]}")
        for tool in TOOLS:
            here, there = files(HERE / tool), files(target / tool)
            # languages.py is the saved language list, which the linters renew by themselves: no difference to report
            names = sorted(n for n in {*here, *there} if here.get(n) != there.get(n) and n != "languages.py")
            if not names and (target / tool).is_dir():
                continue
            different += len(names)
            print(f"{'renewed' if a.write else 'differs'}: {target / tool}: {', '.join(names)}")
            if a.write:
                if (target / tool).is_dir():
                    shutil.rmtree(target / tool)
                shutil.copytree(HERE / tool, target / tool, ignore=shutil.ignore_patterns(*SKIP))
    if not different:
        print("identical")
    sys.exit(1 if different and not a.write else 0)


if __name__ == "__main__":
    main()
