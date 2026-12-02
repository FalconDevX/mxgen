"""Operacje wysokiego poziomu wspolne dla wiersza polecen i okienka."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from mxgen import apply as applier
from mxgen import dsl, projcopy, selfcheck, templates
from mxgen.build import build_document, clone_document
from mxgen.checker import PyChecker
from mxgen.dsl import Problem
from mxgen.mprio import FormatError, Project, decode, encode, guid_text
from mxgen.templates import MICROFLOW_TYPE, Templates
from mxgen.validate import validate

#: Polecenie skryptu -> szablony, bez ktorych nie zadziala.
COMMANDS = {
    "microflow (start i koniec)": ("microflow", "start", "end", "flow", "type_Void"),
    "param": ("param", "type_Object"),
    "typy proste (String, Integer, Boolean, Decimal, DateTime, list of)": (
        "type_String", "type_Integer", "type_Boolean", "type_Decimal", "type_DateTime", "type_List"),
    "returns / return wartosc": ("end_value",),
    "retrieve X: list of ... from database": ("retrieve_db_list",),
    "retrieve X: Encja from database": ("retrieve_db_first",),
    "... where '[xpath]'": ("xpath",),
    "retrieve ... by association": ("retrieve_assoc",),
    "create": ("create", "create_item"),
    "przypisanie asocjacji w create/change": ("assoc_item",),
    "change": ("change", "change_item"),
    "commit": ("commit",),
    "delete": ("delete",),
    "var": ("var_create",),
    "set": ("var_set",),
    "call": ("call", "call_arg"),
    "log": ("log",),
    "if / else": ("split", "merge", "flow_true", "flow_false"),
    "loop": ("loop",),
    "continue": ("continue",),
}


class ServiceError(Exception):
    pass


@dataclass
class Outcome:
    ok: bool
    lines: list[str] = field(default_factory=list)


def load_templates(path: Path | None = None) -> Templates:
    path = Path(path) if path else templates.default_path()
    if not path.is_file():
        raise ServiceError("nie ma jeszcze nauczonych szablonow. Uruchom: python -m mxgen learn PROJEKT.mpr")
    return Templates.load(path)


def learn(mpr: Path, module: str, path: Path | None = None) -> tuple[Templates, Path]:
    project = Project(mpr)
    t = templates.learn(project, module)
    selfcheck.run(project, t)
    path = Path(path) if path else templates.default_path()
    t.save(path)
    return t, path


def available_commands(t: Templates) -> tuple[list[str], list[str]]:
    yes = [c for c, names in COMMANDS.items() if t.has(*names)]
    return yes, [c for c in COMMANDS if c not in yes]


def learn_report(t: Templates) -> list[str]:
    lines = [f"Szablony z projektu {t.project} (Mendix {t.version}), modul {t.module}, {t.learned_at}", ""]
    for ref in templates.REFERENCES:
        note = t.notes.get(ref, "nie sprawdzono")
        if note:
            lines.append(f"[BRAK ] {ref}: {note}")
        elif t.checks.get(ref):
            lines.append(f"[UWAGA] {ref}: nauczony, ale odtworzenie rozni sie od wzorca: {t.checks[ref]}")
        else:
            lines.append(f"[OK   ] {ref}: nauczony i odtworzony 1:1")
    yes, no = available_commands(t)
    lines += ["", "Dostepne polecenia:"] + [f"  + {c}" for c in yes]
    if no:
        lines += ["Niedostepne (brak wzorca):"] + [f"  - {c}" for c in no]
    return lines


def check_script(mpr: Path, text: str, t: Templates):
    """Zwraca (drzewo skryptu albo None, problemy, ostrzezenia, kontener)."""
    try:
        mf = dsl.parse(text)
    except dsl.ScriptError as e:
        return None, e.problems, [], b""
    result = validate(mf, Project(mpr), t)
    return mf, result.problems, result.warnings, result.container_id


def _format(problems: list[Problem], prefix: str) -> list[str]:
    return [f"{prefix} {p}" for p in problems]


def check(mpr: Path, text: str, t: Templates) -> Outcome:
    mf, problems, warnings, _ = check_script(mpr, text, t)
    lines = _format(problems, "[BLAD ]") + _format(warnings, "[UWAGA]")
    if not problems:
        lines.append(f"[OK   ] skrypt poprawny: {mf.qname}")
    return Outcome(not problems, lines)


def _used_references(doc_templates: Templates, mf: dsl.Microflow) -> list[str]:
    """Wzorce z roznicami w samokontroli (tylko informacja przy build)."""
    return [f"{ref}: {diff}" for ref, diff in doc_templates.checks.items() if diff]


def build(mpr: Path, text: str, t: Templates, work: Path | None = None, apply_now: bool = False) -> Outcome:
    mf, problems, warnings, container = check_script(mpr, text, t)
    lines = _format(problems, "[BLAD ]") + _format(warnings, "[UWAGA]")
    if problems:
        return Outcome(False, lines + ["Niczego nie zapisano."])
    doc = build_document(mf, t)
    return _finish(mpr, doc, container, mf.qname, lines, t, work, apply_now)


def clone(mpr: Path, source: str, new_name: str, work: Path | None = None, apply_now: bool = False) -> Outcome:
    project = Project(mpr)
    module = source.partition(".")[0]
    docs = project.documents(module)
    uid = docs.get(source.partition(".")[2])
    if uid is None:
        return Outcome(False, [f"[BLAD ] nie ma dokumentu {source}"])
    if new_name in docs:
        return Outcome(False, [f"[BLAD ] w module {module} jest juz dokument {new_name}"])
    doc = clone_document(project.doc(uid), new_name)
    return _finish(mpr, doc, project.rows[uid].container_id, f"{module}.{new_name}", [], None, work, apply_now)


def _finish(mpr, doc, container, label, lines, t, work, apply_now) -> Outcome:
    try:
        pending, copy = applier.build(mpr, doc, container, label, work)
    except (applier.ApplyError, FormatError) as e:
        return Outcome(False, lines + [f"[BLAD ] {e}", "Niczego nie zapisano. Oryginal bez zmian."])
    lines.append(f"[OK   ] {label}: przygotowano na kopii projektu (kontrola spojnosci bez nowych problemow)")
    lines.append(f"        kopia do obejrzenia w Studio Pro: {copy}")
    if t is not None:
        for note in _used_references(t, None):
            lines.append(f"[UWAGA] wzorzec nieodtworzony 1:1 - {note}")
    if not apply_now:
        lines.append("Nastepny krok: otworz kopie w Studio Pro, sprawdz microflow i panel Errors, zamknij Studio Pro,")
        lines.append("               a potem: python -m mxgen apply PROJEKT.mpr")
        return Outcome(True, lines)
    return Outcome(*_apply(mpr, work, lines))


def _apply(mpr, work, lines):
    try:
        pending = applier.apply(mpr, work)
    except (applier.ApplyError, FormatError) as e:
        return False, lines + [f"[BLAD ] {e}", "Oryginal bez zmian."]
    lines.append(f"[OK   ] {pending.label}: zapisano w projekcie (jednostka {guid_text(pending.unit_id)})")
    lines.append("Otworz projekt w Studio Pro i sprawdz panel Errors. W razie klopotow: python -m mxgen undo PROJEKT.mpr")
    return True, lines


def apply(mpr: Path, work: Path | None = None) -> Outcome:
    return Outcome(*_apply(mpr, work, []))


def undo(mpr: Path, work: Path | None = None) -> Outcome:
    try:
        label = applier.undo(mpr, work)
    except (applier.ApplyError, FormatError) as e:
        return Outcome(False, [f"[BLAD ] {e}"])
    return Outcome(True, [f"[OK   ] cofnieto zapis {label}; projekt jest bajt w bajt taki jak przed zapisem"])


def doctor(mpr: Path) -> Outcome:
    """Sprawdza, czy projekt wyglada tak, jak zaklada narzedzie. Niczego nie zapisuje."""
    lines, ok = [], True
    try:
        project = Project(mpr)
    except FormatError as e:
        return Outcome(False, [f"[BLAD ] {e}"])
    lines.append(f"[OK   ] format MPR v2, Mendix {project.version or '?'}, jednostek: {len(project.rows)}")
    busy = [p.name for p in projcopy.sidecars(project.mpr)]
    lines.append(f"[UWAGA] projekt wyglada na otwarty: {', '.join(busy)}" if busy
                 else "[OK   ] projekt nie jest otwarty w Studio Pro (brak pliku blokady)")
    bad = 0
    for uid in project.rows:
        try:
            raw = project.raw(uid)
            if encode(decode(raw)) != raw:
                bad += 1
        except Exception:  # noqa: BLE001
            bad += 1
    if bad:
        ok = False
        lines.append(f"[BLAD ] {bad} jednostek nie przechodzi odczytu i ponownego zapisu bajt w bajt")
    else:
        lines.append("[OK   ] kazda jednostka po odczycie i ponownym zakodowaniu jest bajt w bajt taka sama")
    try:
        applier.model_row(project, MICROFLOW_TYPE)
        lines.append("[OK   ] regula sciezki pliku i hash zawartosci zgadzaja sie z istniejacym microflowem")
    except FormatError as e:
        ok = False
        lines.append(f"[BLAD ] {e}")
    result = PyChecker().check(project.mpr)
    if result.ok:
        lines.append(f"[OK   ] kontrola spojnosci: 0 problemow ({result.duration_s} s)")
    else:
        lines.append(f"[UWAGA] kontrola spojnosci: {len(result.lines)} problemow juz w projekcie "
                     f"(kody: {', '.join(result.codes())}); przy zapisie licza sie tylko nowe")
        lines += ["        " + line for line in result.lines[:10]]
    lines.append(f"[{'OK   ' if isinstance(project.transaction, str) else 'UWAGA'}] tabela _Transaction: "
                 f"{'jest' if isinstance(project.transaction, str) else 'brak albo inny ksztalt - nie bedzie aktualizowana'}")
    return Outcome(ok, lines)
