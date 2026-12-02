#!/usr/bin/env python
r"""Kopiuje model projektu testowego (.mpr + mprcontents/) do fixtures/project/.

    python tools/sync_fixture.py C:\sciezka\MxGenTest\MxGenTest.mpr

Uruchamiaj po kazdej zmianie projektu testowego w Studio Pro (Studio Pro zamkniete),
potem `git add fixtures && git commit`.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from mxgen.projcopy import digest, sync_fixture  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    mpr = Path(sys.argv[1])
    if not mpr.is_file():
        print(f"nie ma pliku: {mpr}")
        return 2
    new = sync_fixture(mpr, REPO / "fixtures" / "project")
    print(f"skopiowano {len(digest(new))} plikow do {new.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
