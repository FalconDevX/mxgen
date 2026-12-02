"""Bezpieczne dodanie nowej jednostki do projektu: build -> apply -> undo.

    build   kontrola spojnosci oryginalu (stan bazowy), kopia projektu, zapis na KOPII,
            kontrola kopii (licza sie tylko nowe problemy). Oryginal jest tylko czytany.
            Kopie mozna otworzyc w Studio Pro i obejrzec wynik.
    apply   kopia zapasowa pliku .mpr, ten sam zapis w oryginale, kontrola po zapisie.
            Kazdy blad = przywrocenie kopii zapasowej.
    undo    przywraca stan sprzed ostatniego apply, bajt w bajt.

Zapis to zawsze: jeden nowy plik `.mxunit`, jeden nowy wiersz w tabeli `Unit` i nowy
`LastTransactionID`. Istniejacych jednostek nie zmieniamy. Wartosci kolumn, ktorych
znaczenia nie znamy (ContainmentName, TreeConflict, ContentsConflicts), kopiujemy
z wiersza istniejacego microflowa w tym samym projekcie.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

import bson

from mxgen import projcopy
from mxgen.checker import PyChecker, new_issue_lines
from mxgen.mprio import (FormatError, Project, contents_hash, decode, encode, guid_text, is_guid,
                         unit_file)
from mxgen.templates import local_dir

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class ApplyError(Exception):
    """Zmiany nie da sie bezpiecznie wprowadzic. Oryginal pozostaje bez zmian."""


@dataclass
class Pending:
    """Przygotowana zmiana: jedna nowa jednostka."""
    label: str                  # np. 'Sales.ACT_Przelicz'
    unit_id: bytes
    container_id: bytes
    containment: str
    tree_conflict: object
    contents_conflicts: object
    data: bytes
    update_transaction: bool
    original_digest: str        # odcisk projektu w chwili build
    created: str

    def to_bson(self) -> bytes:
        return bson.encode({"format": 1, **self.__dict__})

    @classmethod
    def from_bson(cls, data: bytes) -> "Pending":
        d = bson.decode(data)
        d.pop("format", None)
        return cls(**d)


# ----------------------------------------------------------------------------- pomocnicze

def workspace(mpr: Path, base: Path | None = None) -> Path:
    """Katalog roboczy danego projektu (kopia do obejrzenia, przygotowana zmiana, kopie zapasowe)."""
    mpr = Path(mpr).resolve()
    tag = hashlib.sha1(str(mpr.parent).lower().encode("utf-8")).hexdigest()[:8]
    return (Path(base) if base else local_dir() / "work") / f"{mpr.stem}-{tag}"


def digest_id(mpr: Path) -> str:
    """Jeden odcisk calego modelu (.mpr + mprcontents/)."""
    h = hashlib.sha256()
    for name, value in sorted(projcopy.digest(Path(mpr)).items()):
        h.update(f"{name}={value}\n".encode("utf-8"))
    return h.hexdigest()


def studio_pro_running() -> bool:
    """Czy dziala proces Studio Pro (systemowy tasklist). Gdy nie da sie sprawdzic: False."""
    if os.name != "nt" or os.environ.get("MXGEN_SKIP_PROCESS_CHECK"):
        return False
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.lower().startswith('"studiopro') for line in out.splitlines())


def require_closed(mpr: Path, check_process: bool) -> None:
    busy = projcopy.sidecars(Path(mpr))
    if busy:
        raise ApplyError(f"projekt jest otwarty albo praca zostala przerwana (pliki: "
                         f"{', '.join(p.name for p in busy)}). Zamknij Studio Pro i sprobuj ponownie.")
    if check_process and studio_pro_running():
        raise ApplyError("Studio Pro jest uruchomione. Zamknij je przed zapisem do projektu.")


def model_row(project: Project, type_name: str):
    """Wiersz istniejacej jednostki tego samego typu; sprawdza na nim nasze zalozenia o formacie."""
    for uid in project.by_containment("Documents"):
        try:
            raw = project.raw(uid)
            doc = decode(raw)
        except Exception:  # noqa: BLE001 - uszkodzona jednostka nie moze byc wzorem
            continue
        if doc.get("$Type") != type_name:
            continue
        row = project.rows[uid]
        if not is_guid(doc.get("$ID")) or bytes(doc["$ID"]) != uid:
            raise FormatError("$ID dokumentu rozni sie od UnitID - nie rozumiem formatu projektu")
        if contents_hash(raw) != row.contents_hash:
            raise FormatError("ContentsHash nie jest base64(sha256(plik)) - nie rozumiem formatu projektu")
        if encode(doc) != raw:
            raise FormatError("ponowne zakodowanie jednostki nie daje tych samych bajtow - "
                              "nie umiem pisac plikow tego projektu")
        return row
    raise FormatError(f"w projekcie nie ma zadnej jednostki typu {type_name}, na ktorej moglbym sie wzorowac")


def add_unit(mpr: Path, p: Pending) -> list[Path]:
    """Dopisuje jednostke do projektu pod sciezka `mpr`. Zwraca utworzone pliki i katalogi."""
    mpr = Path(mpr)
    path = unit_file(mpr, p.unit_id)
    if path.exists():
        raise ApplyError(f"plik {path.name} juz istnieje")
    created: list[Path] = [d for d in (path.parent.parent, path.parent) if not d.exists()]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(p.data)
    created.append(path)
    con = sqlite3.connect(str(mpr), isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
        con.execute("insert into Unit (UnitID, ContainerID, ContainmentName, TreeConflict, "
                    "ContentsHash, ContentsConflicts) values (?, ?, ?, ?, ?, ?)",
                    (p.unit_id, p.container_id, p.containment, p.tree_conflict,
                     contents_hash(p.data), p.contents_conflicts))
        if p.update_transaction:
            con.execute("update _Transaction set LastTransactionID = ?", (str(uuid.uuid4()),))
        con.execute("COMMIT")
    except BaseException:
        try:
            con.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        con.close()
        remove_created(created)
        raise
    con.close()
    return created


def remove_created(created: list[Path]) -> None:
    for path in sorted(created, key=lambda x: len(x.parts), reverse=True):
        try:
            if path.is_dir():
                path.rmdir()
            elif path.exists():
                path.unlink()
        except OSError:
            pass


def _replace_file(src: Path, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".mxgen-tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dest)


def _now() -> str:
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")


# ----------------------------------------------------------------------------- build / apply / undo

def build(mpr: Path, doc: dict, container_id: bytes, label: str, work: Path | None = None,
          checker=None) -> tuple[Pending, Path]:
    """Przygotowuje zmiane i kopie projektu z ta zmiana. Zwraca (zmiana, sciezka .mpr kopii)."""
    mpr = Path(mpr).resolve()
    checker = checker or PyChecker()
    require_closed(mpr, check_process=False)
    project = Project(mpr)
    if container_id not in project.rows:
        raise ApplyError("kontener nowej jednostki nie istnieje w projekcie")
    unit_id = bytes(doc["$ID"])
    if unit_id in project.rows:
        raise ApplyError("jednostka o tym $ID juz istnieje")
    row = model_row(project, doc["$Type"])
    data = encode(doc)
    if decode(data) != doc:
        raise ApplyError("dokument nie przechodzi kodowania BSON bez zmian")
    before = projcopy.digest(mpr)
    pending = Pending(label, unit_id, container_id, row.containment, row.tree_conflict,
                      row.contents_conflicts, data,
                      isinstance(project.transaction, str) and bool(UUID_RE.fullmatch(project.transaction)),
                      digest_id(mpr), _now())
    baseline = checker.check(mpr)

    ws = workspace(mpr, work)
    build_dir = ws / "build"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    copy = projcopy.copy_project(mpr, build_dir)
    try:
        add_unit(copy, pending)
        new = new_issue_lines(baseline, checker.check(copy))
        if new:
            raise ApplyError("kontrola spojnosci kopii wykryla nowe problemy:\n  " + "\n  ".join(new[:20]))
        if Project(copy).doc(unit_id) != doc:
            raise ApplyError("jednostka odczytana z kopii rozni sie od zapisanej")
    except BaseException:
        shutil.rmtree(build_dir, ignore_errors=True)
        raise
    if projcopy.digest(mpr) != before:
        shutil.rmtree(build_dir, ignore_errors=True)
        raise ApplyError("oryginal zmienil sie w trakcie build - przerwano")
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "pending.bson").write_bytes(pending.to_bson())
    return pending, copy


def load_pending(mpr: Path, work: Path | None = None) -> Pending:
    path = workspace(mpr, work) / "pending.bson"
    if not path.is_file():
        raise ApplyError("nie ma przygotowanej zmiany dla tego projektu; najpierw uruchom 'build'")
    return Pending.from_bson(path.read_bytes())


def apply(mpr: Path, work: Path | None = None, checker=None) -> Pending:
    """Przenosi przygotowana zmiane do oryginalu. Przy kazdym bledzie przywraca stan sprzed zapisu."""
    mpr = Path(mpr).resolve()
    checker = checker or PyChecker()
    ws = workspace(mpr, work)
    pending = load_pending(mpr, work)
    require_closed(mpr, check_process=True)
    pre = digest_id(mpr)
    if pre != pending.original_digest:
        raise ApplyError("projekt zmienil sie od czasu 'build'. Uruchom 'build' ponownie.")
    baseline = checker.check(mpr)
    backup = ws / "backups" / _now()
    backup.mkdir(parents=True)
    shutil.copyfile(mpr, backup / mpr.name)
    info = {"label": pending.label, "unit": guid_text(pending.unit_id), "state": "started",
            "pre_digest": pre, "post_digest": "", "created": []}
    (backup / "backup.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    created: list[Path] = []
    try:
        created = add_unit(mpr, pending)
        new = new_issue_lines(baseline, checker.check(mpr))
        if new:
            raise ApplyError("kontrola spojnosci po zapisie wykryla nowe problemy:\n  " + "\n  ".join(new[:20]))
    except BaseException:
        _restore(mpr, backup, created)
        info["state"] = "failed"
        (backup / "backup.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
        if digest_id(mpr) != pre:
            raise ApplyError(f"NIE UDALO SIE przywrocic projektu po bledzie. Kopia pliku .mpr: {backup}")
        raise
    info.update(state="applied", post_digest=digest_id(mpr),
                created=[p.relative_to(mpr.parent).as_posix() for p in created])
    (backup / "backup.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    (ws / "pending.bson").unlink(missing_ok=True)
    return pending


def _restore(mpr: Path, backup: Path, created: list[Path]) -> None:
    _replace_file(backup / mpr.name, mpr)
    for side in projcopy.SQLITE_SIDECARS:
        mpr.with_name(mpr.name + side).unlink(missing_ok=True)
    remove_created(created)


def last_backup(mpr: Path, work: Path | None = None) -> tuple[Path, dict] | None:
    root = workspace(mpr, work) / "backups"
    if not root.is_dir():
        return None
    for backup in sorted((d for d in root.iterdir() if d.is_dir()), reverse=True):
        try:
            info = json.loads((backup / "backup.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if info.get("state") in ("applied", "undone"):
            return backup, info
    return None


def undo(mpr: Path, work: Path | None = None) -> str:
    """Cofa ostatnie apply. Zwraca opis cofnietej zmiany."""
    mpr = Path(mpr).resolve()
    found = last_backup(mpr, work)
    if found is None or found[1]["state"] != "applied":
        raise ApplyError("nie ma zapisu, ktory daloby sie cofnac")
    backup, info = found
    require_closed(mpr, check_process=True)
    if digest_id(mpr) != info["post_digest"]:
        raise ApplyError("projekt zmienil sie po zapisie (np. zostal zapisany w Studio Pro), wiec nie "
                         "przywracam starej kopii. Usun microflow recznie w Studio Pro.")
    _restore(mpr, backup, [mpr.parent / rel for rel in info["created"]])
    if digest_id(mpr) != info["pre_digest"]:
        raise ApplyError(f"po cofnieciu projekt rozni sie od stanu sprzed zapisu. Kopia pliku .mpr: {backup}")
    info["state"] = "undone"
    (backup / "backup.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return info["label"]
