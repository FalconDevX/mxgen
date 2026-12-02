"""Wiersz polecen: python -m mxgen <polecenie> ...

    learn   PROJEKT.mpr                 naucz szablony z wzorcowych microflowow REF_...
    status                              pokaz, czego nauczono i ktore polecenia sa dostepne
    doctor  PROJEKT.mpr                 sprawdz, czy narzedzie rozumie format projektu
    check   PROJEKT.mpr SKRYPT.mxs      sprawdz skrypt (niczego nie zapisuje)
    build   PROJEKT.mpr SKRYPT.mxs      przygotuj microflow na kopii projektu
    apply   PROJEKT.mpr                 przenies przygotowana zmiane do projektu
    undo    PROJEKT.mpr                 cofnij ostatni zapis
    clone   PROJEKT.mpr Modul.Zrodlo NowaNazwa   skopiuj istniejacy microflow pod nowa nazwa
    dump    PROJEKT.mpr Modul.Nazwa     wypisz dokument jako JSON
    gui                                 okienko
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from bson.int64 import Int64

from mxgen import service
from mxgen.mprio import FormatError, Project, guid_text, is_guid
from mxgen.templates import DEFAULT_MODULE, LearnError


def jsonable(value):
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    if is_guid(value):
        return {"$guid": guid_text(value)}
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": bytes(value).hex()}
    if isinstance(value, Int64):
        return {"$int64": int(value)}
    return value


def _read_script(path: str) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def _finish(outcome: service.Outcome) -> int:
    print("\n".join(outcome.lines))
    return 0 if outcome.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mxgen", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--templates", help="plik szablonow (domyslnie local/templates.bson)")
    parser.add_argument("--work", help="katalog roboczy (domyslnie local/work)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("learn")
    p.add_argument("project")
    p.add_argument("--module", default=DEFAULT_MODULE, help="modul z wzorcami REF_... (domyslnie MxGenTest)")
    sub.add_parser("status")
    sub.add_parser("doctor").add_argument("project")
    for name in ("check", "build"):
        p = sub.add_parser(name)
        p.add_argument("project")
        p.add_argument("script")
        if name == "build":
            p.add_argument("--apply", action="store_true", help="od razu zapisz w projekcie (bez ogladania kopii)")
    sub.add_parser("apply").add_argument("project")
    sub.add_parser("undo").add_argument("project")
    p = sub.add_parser("clone")
    p.add_argument("project")
    p.add_argument("source")
    p.add_argument("new_name")
    p.add_argument("--apply", action="store_true")
    p = sub.add_parser("dump")
    p.add_argument("project")
    p.add_argument("name")
    p.add_argument("-o", "--output")
    sub.add_parser("gui")

    args = parser.parse_args(argv)
    work = Path(args.work) if args.work else None
    try:
        if args.command == "gui":
            from mxgen.gui import run
            return run()
        if args.command == "learn":
            t, path = service.learn(Path(args.project), args.module, args.templates)
            print("\n".join(service.learn_report(t)))
            print(f"\nZapisano: {path}")
            return 0 if t.has("microflow") else 1
        if args.command == "status":
            print("\n".join(service.learn_report(service.load_templates(args.templates))))
            return 0
        if args.command == "doctor":
            return _finish(service.doctor(Path(args.project)))
        if args.command == "dump":
            doc = Project(Path(args.project)).find_document(args.name)
            if doc is None:
                print(f"[BLAD ] nie ma dokumentu {args.name} (podaj Modul.Nazwa)")
                return 1
            text = json.dumps(jsonable(doc), indent=2, ensure_ascii=False)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            else:
                sys.stdout.buffer.write((text + "\n").encode("utf-8"))
            return 0
        if args.command == "apply":
            return _finish(service.apply(Path(args.project), work))
        if args.command == "undo":
            return _finish(service.undo(Path(args.project), work))
        if args.command == "clone":
            return _finish(service.clone(Path(args.project), args.source, args.new_name, work, args.apply))
        t = service.load_templates(args.templates)
        if args.command == "check":
            return _finish(service.check(Path(args.project), _read_script(args.script), t))
        return _finish(service.build(Path(args.project), _read_script(args.script), t, work, args.apply))
    except (service.ServiceError, FormatError, LearnError) as e:
        print(f"[BLAD ] {e}")
        return 1
    except OSError as e:
        print(f"[BLAD ] {type(e).__name__}: {e}")
        return 1
