"""Kontrola spojnosci projektu MPR v2 w czystym Pythonie.

Zastepuje `mx check` tam, gdzie AppLocker blokuje mx.exe. NIE jest odpowiednikiem
`mx check`: nie zna regul modelu Mendixa (bledy CE...), sprawdza tylko to, co da sie
stwierdzic z samych plikow - czy rejestr jednostek, pliki i ich zawartosc sa ze soba
zgodne. Lapie wiec dokladnie te bledy, ktore moze wprowadzic nasz zapis:
zly hash, zla sciezka, zduplikowany $ID, wiszacy wskaznik, zepsuty BSON.

Uzywamy jej zawsze jako porownania "przed" i "po" (liczy sie tylko to, co nowe),
wiec regula, ktora na danym projekcie daje falszywe alarmy, nie blokuje pracy.

Projekt jest tylko czytany; plik .mpr otwieramy z kopii w katalogu tymczasowym.
"""
from __future__ import annotations

import base64
import collections
import hashlib
import shutil
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import bson

CODES = {
    "MXG001": "nie da sie odczytac rejestru jednostek z pliku .mpr",
    "MXG002": "UnitID nie jest 16-bajtowym blobem",
    "MXG003": "brak pliku jednostki w mprcontents/",
    "MXG004": "ContentsHash nie zgadza sie z zawartoscia pliku",
    "MXG005": "plik jednostki nie jest poprawnym dokumentem BSON",
    "MXG006": "$ID dokumentu rozni sie od UnitID",
    "MXG007": "ten sam $ID wystepuje wiecej niz raz w projekcie",
    "MXG008": "ContainerID nie wskazuje istniejacej jednostki",
    "MXG009": "plik .mxunit bez wiersza w tabeli Unit",
    "MXG010": "mprcontents/mprname nie zgadza sie z nazwa pliku .mpr",
    "MXG011": "flow wskazuje na element, ktorego nie ma w tej jednostce",
    "MXG012": "tablica nie zaczyna sie znacznikiem int32",
}
#: Wskazniki po ID, ktore musza trafiac w $ID elementu z tej samej jednostki.
LOCAL_POINTER_KEYS = ("OriginPointer", "DestinationPointer")


@dataclass(frozen=True, order=True)
class Issue:
    code: str
    unit: str          # GUID jednostki tekstowo albo sciezka pliku; '' gdy dotyczy calego projektu
    detail: str = ""

    def line(self) -> str:
        """Linia w tym samym ksztalcie co wyjscie `mx check`, zeby dalo sie je porownywac tak samo."""
        text = CODES[self.code] + (f": {self.detail}" if self.detail else "")
        return f"[error] [{self.code}] \"{text}\" at Unit '{self.unit}'"


def guid_text(blob: bytes) -> str:
    return str(uuid.UUID(bytes_le=bytes(blob)))


def unit_file(mpr: Path, unit_id: bytes) -> Path:
    g = guid_text(unit_id)
    return mpr.parent / "mprcontents" / g[0:2] / g[2:4] / f"{g}.mxunit"


def contents_hash(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def _read_unit_rows(mpr: Path) -> list[tuple]:
    with tempfile.TemporaryDirectory(prefix="mxgen-integrity-") as tmp:
        copy = Path(tmp) / mpr.name
        shutil.copyfile(mpr, copy)
        con = sqlite3.connect(f"{copy.as_uri()}?mode=ro", uri=True)
        try:
            return con.execute(
                "select UnitID, ContainerID, ContainmentName, ContentsHash from Unit").fetchall()
        finally:
            con.close()


class _Walker:
    def __init__(self) -> None:
        self.ids: list[bytes] = []
        self.pointers: list[tuple[str, bytes]] = []
        self.bad_arrays: collections.Counter = collections.Counter()

    def walk(self, node, key: str = "") -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, (bytes, bytearray)) and len(v) == 16:
                    if k == "$ID":
                        self.ids.append(bytes(v))
                    elif k in LOCAL_POINTER_KEYS:
                        self.pointers.append((k, bytes(v)))
                else:
                    self.walk(v, k)
        elif isinstance(node, list):
            first = node[0] if node else None
            if not isinstance(first, int) or isinstance(first, (bool, bson.int64.Int64)):
                self.bad_arrays[key] += 1
            for item in node:
                self.walk(item, key)


def check_project(mpr: Path) -> list[Issue]:
    """Zwraca posortowana liste problemow; pusta lista = projekt spojny."""
    mpr = Path(mpr)
    issues: list[Issue] = []
    try:
        rows = _read_unit_rows(mpr)
    except (OSError, sqlite3.Error) as e:
        return [Issue("MXG001", "", f"{type(e).__name__}: {e}")]

    unit_ids = {bytes(r[0]) for r in rows if isinstance(r[0], bytes) and len(r[0]) == 16}
    expected_files: set[Path] = set()
    id_owners: dict[bytes, list[str]] = {}   # $ID -> jednostki, w ktorych wystapil (z powtorzeniami)

    for unit_id, container_id, _containment, stored_hash in rows:
        if not isinstance(unit_id, bytes) or len(unit_id) != 16:
            issues.append(Issue("MXG002", repr(unit_id)[:60]))
            continue
        name = guid_text(unit_id)
        if not isinstance(container_id, bytes) or container_id not in unit_ids:
            issues.append(Issue("MXG008", name))
        path = unit_file(mpr, unit_id)
        expected_files.add(path)
        try:
            data = path.read_bytes()
        except OSError:
            issues.append(Issue("MXG003", name, path.relative_to(mpr.parent).as_posix()))
            continue
        if stored_hash != contents_hash(data):
            issues.append(Issue("MXG004", name))
        try:
            doc = bson.decode(data)
        except Exception as e:  # noqa: BLE001 - kazdy blad dekodowania to ten sam problem
            issues.append(Issue("MXG005", name, type(e).__name__))
            continue
        top = doc.get("$ID")
        if not isinstance(top, (bytes, bytearray)) or bytes(top) != unit_id:
            issues.append(Issue("MXG006", name))
        w = _Walker()
        w.walk(doc)
        local = set(w.ids)
        for i in w.ids:
            id_owners.setdefault(i, []).append(name)
        for key, target in w.pointers:
            if target not in local:
                issues.append(Issue("MXG011", name, f"{key} -> {guid_text(target)}"))
        for key, n in sorted(w.bad_arrays.items()):
            issues.append(Issue("MXG012", name, f"pole {key} ({n}x)"))

    for dup, owners in id_owners.items():
        if len(owners) > 1:
            issues.append(Issue("MXG007", guid_text(dup),
                                f"{len(owners)}x, w jednostkach: " + ", ".join(sorted(set(owners)))))

    contents = mpr.parent / "mprcontents"
    if contents.is_dir():
        for f in contents.rglob("*.mxunit"):
            if f not in expected_files:
                issues.append(Issue("MXG009", f.relative_to(mpr.parent).as_posix()))
        mprname = contents / "mprname"
        if mprname.is_file():
            recorded = mprname.read_bytes().decode("utf-8", "replace").strip()
            if recorded != mpr.name:
                issues.append(Issue("MXG010", "", f"mprname={recorded!r}, plik={mpr.name!r}"))
    return sorted(issues)
