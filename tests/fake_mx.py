"""Udawany mx.exe do testow: `python fake_mx.py check <mpr>` itd.

Zachowuje sie tak, jak opisuje dokumentacja (docs/format.md): wypisuje bledy w formacie
`[error] [CE....]`, konczy linia podsumowania i - jak prawdziwy mx check - smieci
w katalogu projektu (theme-cache/), zeby testy pilnowaly pracy na kopii.
"""
import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "--help":
        print("Usage: mx [check|dump-mpr|show-version] ...")
        return 0
    cmd, rest = argv[0], argv[1:]
    if "--help" in rest:
        print(f"Usage: mx {cmd} [OPTIONS] INPUT")
        return 0
    mpr = Path(rest[-1])
    if cmd == "show-version":
        print("10.24.0")
        return 0
    if cmd == "dump-mpr":
        print(json.dumps({"units": [], "source": str(mpr)}))
        return 0
    if cmd == "check":
        (mpr.parent / "theme-cache").mkdir(exist_ok=True)
        (mpr.parent / "theme-cache" / "junk.txt").write_text("x")
        print(f"Checking app {mpr} for issues...")
        print("[error] [CE0117] \"Error(s) in expression.\" at Microflow 'MxGenTest.REF_Full'")
        print("[warning] [CW0001] \"Something minor.\" at Page 'X'")
        print("The app contains: 1 errors.")
        return 1
    print(f"unknown command {cmd}", file=sys.stderr)
    return 64


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
