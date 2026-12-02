#!/usr/bin/env python
"""verify_stage0.py - weryfikacja etapu 0. Uruchamiasz na komputerze z Mendixem.

    python verify_stage0.py C:\\sciezka\\MxGenTest\\MxGenTest.mpr

Co robi (oryginalny projekt jest tylko czytany):
  1. sprawdza, ze projekt jest w formacie MPR v2 i ze Studio Pro go nie trzyma,
  2. uruchamia explore.py i zapisuje raport do fixtures/explore_output.txt,
  3. sprawdza liste wzorcowych microflowow i encji (docs/etap0.md),
  4. uruchamia kontrole spojnosci w Pythonie (mxgen/integrity.py) i zapisuje wynik
     do fixtures/integrity_baseline.json,
  5. OPCJONALNIE probuje `mx.exe check` na KOPII projektu (fixtures/mx_outputs/);
     gdy AppLocker blokuje mx.exe, zapisuje to jako informacje, nie blad,
  6. kopiuje model (.mpr + mprcontents/) do fixtures/project/,
  7. potwierdza, ze oryginal jest bajt w bajt taki sam jak przed uruchomieniem.

Opcje:
  --mx SCIEZKA   sciezka do mx.exe (domyslnie: zmienna MX_EXE albo Program Files\\Mendix)
  --skip-mx      w ogole nie probuj uruchamiac mx.exe
  --no-sync      nie kopiuj modelu do fixtures/project/
"""
from __future__ import annotations

import argparse
import contextlib
import io
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))

import explore  # noqa: E402
from mxgen import projcopy  # noqa: E402
from mxgen.checker import MxChecker, PyChecker, find_mx_exe  # noqa: E402

MODULE = "MxGenTest"
ENTITIES = ("Order", "OrderLine")
ASSOCIATIONS = ("OrderLine_Order",)
REFERENCE_MICROFLOWS = (
    "REF_Empty", "REF_Param", "REF_ParamTypes", "REF_ReturnValue",
    "REF_RetrieveDbList", "REF_RetrieveDbFirst", "REF_RetrieveDbXPath", "REF_RetrieveAssoc",
    "REF_Create", "REF_Change", "REF_Commit", "REF_Delete",
    "REF_VarCreate", "REF_VarChange", "REF_VarTypes",
    "REF_Call", "REF_Log", "REF_Decision", "REF_DecisionTwoEnds", "REF_Loop", "REF_Full",
)

OK, INFO, WARN, FAIL = "OK   ", "INFO ", "UWAGA", "BLAD "


class Results:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, status: str, name: str, detail: str = "") -> None:
        self.rows.append((status, name, detail))
        print(f"[{status}] {name}" + (f" - {detail}" if detail else ""), flush=True)

    @property
    def failed(self) -> bool:
        return any(s == FAIL for s, _, _ in self.rows)


def collect_names(mpr: Path) -> dict[str, set[str]]:
    """{'$Type' -> {Name,...}} dla wszystkich obiektow z nazwa, na dowolnej glebokosci."""
    names: dict[str, set[str]] = {}

    def walk(node) -> None:
        if isinstance(node, dict):
            t, n = node.get("$Type"), node.get("Name")
            if isinstance(t, str) and isinstance(n, str):
                names.setdefault(t, set()).add(n)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for f in projcopy.model_files(mpr)[1:]:
        if f.suffix == ".mxunit":
            with contextlib.suppress(Exception):
                walk(explore.bson.decode(f.read_bytes()))
    return names


def names_of(names: dict[str, set[str]], type_suffix: str) -> set[str]:
    out: set[str] = set()
    for t, ns in names.items():
        if t.endswith(type_suffix):
            out |= ns
    return out


def check_reference_model(mpr: Path, res: Results) -> None:
    if explore.bson is None:
        res.add(FAIL, "modul bson", "zainstaluj: conda install -c conda-forge pymongo")
        return
    names = collect_names(mpr)
    modules = {n for t, ns in names.items()
               if t.split("$")[-1] in ("Module", "ModuleImpl") for n in ns}
    res.add(OK if MODULE in modules else FAIL, f"modul {MODULE}",
            "" if MODULE in modules else f"znalezione moduly: {', '.join(sorted(modules)) or 'brak'}")
    flows = names_of(names, "$Microflow")
    missing = [m for m in REFERENCE_MICROFLOWS if m not in flows]
    res.add(OK if not missing else FAIL,
            f"wzorcowe microflowy ({len(REFERENCE_MICROFLOWS) - len(missing)}/{len(REFERENCE_MICROFLOWS)})",
            "brakuje: " + ", ".join(missing) if missing else "")
    # Nazwy typow encji/asocjacji nie sa jeszcze potwierdzone, stad tylko ostrzezenia.
    entities = {n for t, ns in names.items() if "$Entity" in t for n in ns}
    miss_e = [e for e in ENTITIES if e not in entities]
    res.add(OK if not miss_e else WARN, "encje " + ", ".join(ENTITIES),
            "nie znaleziono: " + ", ".join(miss_e) if miss_e else "")
    assocs = {n for t, ns in names.items() if "$Association" in t for n in ns}
    miss_a = [a for a in ASSOCIATIONS if a not in assocs]
    res.add(OK if not miss_a else WARN, "asocjacja " + ", ".join(ASSOCIATIONS),
            "nie znaleziono: " + ", ".join(miss_a) if miss_a else "")


def run_integrity(mpr: Path, out: Path, res: Results) -> None:
    """Podstawowa kontrola projektu: czysty Python, bez mx.exe."""
    result = PyChecker().check(mpr)
    result.save(out)
    codes = sorted(set(result.codes("MXG")))
    if result.returncode == 0:
        res.add(OK, "kontrola spojnosci (Python)", f"0 problemow, {result.duration_s} s")
    else:
        # Na projekcie prosto ze Studio Pro kazdy problem oznacza, ze nasza regula jest
        # zbyt ostra albo hipoteza o formacie nietrafiona - to informacja, nie wina projektu.
        res.add(WARN, "kontrola spojnosci (Python)",
                f"{result.error_count()} problemow na nietknietym projekcie, kody: "
                f"{', '.join(codes)}; szczegoly: {out.name}")


def run_explore(mpr: Path, out: Path, res: Results) -> None:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = explore.cmd_report(mpr, out, [], 2000)
    text = buf.getvalue()
    res.add(OK if code == 0 else FAIL, "raport explore.py", f"zapisany: {out.name}")
    for line in text.splitlines():
        if line.startswith("WYNIK H"):
            res.add(OK if "POTWIERDZONA" in line and "NIEPOTWIERDZONA" not in line else WARN,
                    line.split(":", 1)[0], line.split(":", 1)[1].strip())
        elif line.startswith("ROUND-TRIP"):
            res.add(OK if line.rstrip().endswith("rozne 0") else WARN, "round-trip BSON",
                    line.split(":", 1)[1].strip())


def make_checker(mx_path: Path | None, res: Results) -> tuple[MxChecker | None, str]:
    mx_exe = mx_path or find_mx_exe()
    if mx_exe is None or not Path(mx_exe).is_file():
        res.add(INFO, "mx.exe", "nie znaleziono (opcjonalny; mozna podac --mx SCIEZKA)")
        return None, ""
    install = Path(mx_exe).resolve().parent.parent.name
    res.add(OK if install.startswith("10.24") else WARN, "mx.exe znaleziony",
            f"katalog instalacji: {install}")
    return MxChecker(mx_exe), install


def run_mx(mpr: Path, checker: MxChecker, install: str, out_dir: Path, res: Results) -> None:
    help_text = [f"mx.exe z instalacji: {install}", ""]
    for args in (["--help"], ["check", "--help"]):
        r = checker.run(args)
        help_text += [f"$ mx {' '.join(args)}   (kod wyjscia: {r.returncode})",
                      r.launch_error, r.stdout, r.stderr, ""]
        if not r.launched:
            res.add(INFO, "mx.exe zablokowany", f"{r.launch_error}  - zgodnie z oczekiwaniem "
                    "(AppLocker); kontrola projektu odbywa sie w Pythonie")
            break
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "mx_help.txt").write_text("\n".join(help_text), encoding="utf-8")
    if not r.launched:
        return

    # mx check dopisuje pliki do katalogu projektu (theme-cache/, deployment/), stad kopia.
    with tempfile.TemporaryDirectory(prefix="mxgen-check-") as tmp:
        copy = projcopy.copy_project(mpr, Path(tmp) / "project")
        scrub = [(copy.parent, "<PROJECT>")]
        result = checker.check(copy)
        # Dodatkowo: wersja i oficjalny zrzut modulu testowego jako JSON (skladnia opcji
        # wg dokumentacji, niepotwierdzona - niepowodzenie jest tylko ostrzezeniem).
        version = checker.run(["show-version", str(copy)], scrub=scrub)
        dump = checker.run(["dump-mpr", "--module-names", MODULE, str(copy)], scrub=scrub)
    result.save(out_dir / "stage0_baseline.json")
    version.save(out_dir / "show_version.json")
    if dump.launched and dump.returncode == 0 and dump.stdout.strip():
        (out_dir / f"dump_mpr_{MODULE}.json").write_text(dump.stdout, encoding="utf-8")
        res.add(OK, "mx dump-mpr", f"zrzut modulu {MODULE}: {len(dump.stdout)} znakow")
    else:
        dump.save(out_dir / "dump_mpr_failed.json")
        res.add(WARN, "mx dump-mpr", f"kod wyjscia {dump.returncode}; szczegoly w dump_mpr_failed.json")
    if not result.launched:
        res.add(INFO, "mx check", f"nie wystartowal: {result.launch_error}")
        return
    res.add(OK, "mx check uruchomiony na kopii",
            f"kod wyjscia {result.returncode}, {result.duration_s} s, "
            f"bledy CE: {len(result.codes('CE'))}, podsumowanie: {result.error_count()} bledow, "
            f"wynik: {out_dir.name}/stage0_baseline.json")
    if not (result.stdout.strip() or result.stderr.strip()):
        res.add(WARN, "mx check nic nie wypisal", "sprawdz recznie, jak wyglada wynik")


def main(argv: list[str] | None = None, fixtures: Path | None = None,
         checker: MxChecker | None = None) -> int:
    """`fixtures` i `checker` sa podstawiane tylko w testach."""
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mpr", type=Path)
    ap.add_argument("--mx", type=Path)
    ap.add_argument("--skip-mx", action="store_true")
    ap.add_argument("--no-sync", action="store_true")
    args = ap.parse_args(argv)
    fixtures = fixtures or REPO / "fixtures"

    mpr = args.mpr.resolve()
    if not mpr.is_file():
        print(f"nie ma pliku: {mpr}")
        return 2
    res = Results()
    before = projcopy.digest(mpr)

    contents = mpr.parent / "mprcontents"
    units = [p for p in before if p.endswith(".mxunit")]
    res.add(OK if contents.is_dir() and units else FAIL, "format MPR v2",
            f"mprcontents/ z {len(units)} plikami .mxunit" if units else
            "brak mprcontents/ - przekonwertuj projekt do MPR v2 (patrz docs/etap0.md)")
    busy = projcopy.sidecars(mpr)
    procs = explore.studio_pro_processes()
    res.add(WARN if busy or (isinstance(procs, list) and procs) else OK, "Studio Pro zamkniete",
            f"pliki robocze: {[p.name for p in busy]}, procesy: {procs}" if busy or procs else "")

    run_explore(mpr, fixtures / "explore_output.txt", res)
    check_reference_model(mpr, res)

    run_integrity(mpr, fixtures / "integrity_baseline.json", res)

    if args.skip_mx:
        res.add(INFO, "mx check", "pominiety (--skip-mx)")
    else:
        install = "(podstawiony w tescie)"
        if checker is None:
            checker, install = make_checker(args.mx, res)
        if checker is not None:
            run_mx(mpr, checker, install, fixtures / "mx_outputs", res)

    if args.no_sync:
        res.add(WARN, "kopia do fixtures/project/", "pominieta (--no-sync)")
    elif busy:
        res.add(FAIL, "kopia do fixtures/project/", "projekt wyglada na otwarty - zamknij Studio Pro")
    else:
        new = projcopy.sync_fixture(mpr, fixtures / "project")
        same = projcopy.digest(new) == before
        res.add(OK if same else FAIL, "kopia do fixtures/project/",
                f"{len(before)} plikow, identyczne z oryginalem: {same}")

    res.add(OK if projcopy.digest(mpr) == before else FAIL, "oryginal bajt w bajt bez zmian")

    print()
    if res.failed:
        print("ETAP 0: NIEZALICZONY - popraw pozycje oznaczone BLAD i uruchom ponownie.")
        return 1
    print("ETAP 0: dane zebrane. Teraz:")
    print("    git add fixtures && git commit -m \"Etap 0: projekt testowy i wyniki\" && git push")
    print("i w nowej sesji Claude Code: \"Dokoncz etap 0 z docs/PLAN.md: uzupelnij docs/format.md"
          " na podstawie fixtures/\".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
