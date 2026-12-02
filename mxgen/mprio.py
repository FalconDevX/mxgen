"""Odczyt projektu Mendix w formacie MPR v2. Ten modul niczego nie zapisuje w projekcie.

Projekt to plik `.mpr` (SQLite z rejestrem jednostek) i katalog `mprcontents/` z plikami
`.mxunit` (BSON). Plik `.mpr` czytamy z kopii w katalogu tymczasowym, zeby SQLite nie
zostawil niczego obok oryginalu.

Nazwy pol modelu domeny uzyte w indeksie (Entities, Attributes, Associations...) pochodza
z projektow zapisanych przez Studio Pro 11.x. Jesli projekt ma inny ksztalt, indeks
oznacza model jako niezrozumialy (`understood = False`) i walidacja skryptu ostrzega,
zamiast zgadywac.
"""
from __future__ import annotations

import base64
import hashlib
import shutil
import sqlite3
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import bson

UNIT_COLUMNS = ("UnitID", "ContainerID", "ContainmentName", "TreeConflict",
                "ContentsHash", "ContentsConflicts")


class FormatError(Exception):
    """Projekt nie wyglada tak, jak zaklada narzedzie. Niczego wtedy nie zapisujemy."""


# ----------------------------------------------------------------------------- podstawy formatu

def guid_text(blob: bytes) -> str:
    """16 bajtow GUID-u (.NET, mieszana kolejnosc bajtow) jako tekst."""
    return str(uuid.UUID(bytes_le=bytes(blob)))


def new_guid() -> bytes:
    return uuid.uuid4().bytes_le


def is_guid(value) -> bool:
    return isinstance(value, (bytes, bytearray)) and len(value) == 16


def unit_file(mpr: Path, unit_id: bytes) -> Path:
    g = guid_text(unit_id)
    return Path(mpr).parent / "mprcontents" / g[0:2] / g[2:4] / f"{g}.mxunit"


def contents_hash(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


def decode(data: bytes) -> dict:
    return bson.decode(data)


def encode(doc: dict) -> bytes:
    return bson.encode(doc)


def is_marker(value) -> bool:
    """Pierwszy element kazdej tablicy Mendixa: znacznik typu listy zapisany jako int32."""
    return isinstance(value, int) and not isinstance(value, (bool, bson.int64.Int64))


def items(array) -> list:
    """Elementy tablicy Mendixa bez znacznika. Dla czegos, co nie jest taka tablica: []."""
    if isinstance(array, list) and array and is_marker(array[0]):
        return array[1:]
    return []


def walk(node, path=()):
    """Wszystkie (sciezka, wartosc) w dokumencie, w kolejnosci zapisu; sciezka to krotka kluczy i indeksow."""
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, path + (i,))


def get_path(node, path):
    for step in path:
        node = node[step]
    return node


def has_path(node, path) -> bool:
    try:
        get_path(node, path)
    except (KeyError, IndexError, TypeError):
        return False
    return True


def set_path(node, path, value) -> None:
    parent = get_path(node, path[:-1])
    if isinstance(parent, dict) and path[-1] not in parent:
        raise KeyError(path[-1])          # nigdy nie dodajemy pola, ktorego wzorzec nie mial
    parent[path[-1]] = value


def path_text(path) -> str:
    out = ""
    for step in path:
        out += f"[{step}]" if isinstance(step, int) else ("." if out else "") + str(step)
    return out


# ----------------------------------------------------------------------------- projekt

@dataclass(frozen=True)
class UnitRow:
    unit_id: bytes
    container_id: bytes
    containment: str
    tree_conflict: object
    contents_hash: str
    contents_conflicts: object


@dataclass
class Entity:
    module: str
    name: str
    attributes: set = field(default_factory=set)
    generalization: str = ""        # 'Modul.Encja' albo ''

    @property
    def qname(self) -> str:
        return f"{self.module}.{self.name}"


@dataclass
class Association:
    module: str
    name: str
    parent: str                     # encja "od" (wlasciciel), np. Sales.OrderLine
    child: str                      # encja "do", np. Sales.Order

    @property
    def qname(self) -> str:
        return f"{self.module}.{self.name}"


def read_registry(mpr: Path):
    """Zwraca (meta, kolumny tabeli Unit, wiersze, LastTransactionID albo None)."""
    mpr = Path(mpr)
    with tempfile.TemporaryDirectory(prefix="mxgen-read-") as tmp:
        copy = Path(tmp) / mpr.name
        shutil.copyfile(mpr, copy)
        con = sqlite3.connect(f"{copy.as_uri()}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
            if "Unit" not in tables:
                raise FormatError("w pliku .mpr nie ma tabeli Unit")
            columns = tuple(r[1] for r in con.execute("pragma table_info(Unit)"))
            rows = con.execute("select * from Unit").fetchall()
            meta = {}
            if "_MetaData" in tables:
                cur = con.execute("select * from _MetaData")
                names = [d[0] for d in cur.description]
                first = cur.fetchone()
                meta = dict(zip(names, first)) if first else {}
            transaction = None
            if "_Transaction" in tables:
                tx = con.execute("select * from _Transaction").fetchall()
                if len(tx) == 1 and len(tx[0]) == 1:
                    transaction = tx[0][0]
            return meta, columns, rows, transaction
        finally:
            con.close()


class Project:
    """Projekt MPR v2 otwarty do odczytu. Dokumenty jednostek sa dekodowane dopiero na zadanie."""

    def __init__(self, mpr: Path) -> None:
        self.mpr = Path(mpr).resolve()
        if not self.mpr.is_file():
            raise FormatError(f"nie ma pliku {self.mpr}")
        if not (self.mpr.parent / "mprcontents").is_dir():
            raise FormatError(
                "obok pliku .mpr nie ma katalogu mprcontents/ - to nie jest format MPR v2")
        try:
            self.meta, self.columns, raw_rows, self.transaction = read_registry(self.mpr)
        except sqlite3.Error as e:
            raise FormatError(f"nie da sie odczytac {self.mpr.name}: {e}") from e
        if self.columns != UNIT_COLUMNS:
            raise FormatError(
                f"tabela Unit ma kolumny {list(self.columns)}, oczekiwano {list(UNIT_COLUMNS)}")
        self.rows: dict[bytes, UnitRow] = {}
        for r in raw_rows:
            if not is_guid(r[0]) or not is_guid(r[1]):
                raise FormatError("UnitID albo ContainerID nie jest 16-bajtowym blobem")
            self.rows[bytes(r[0])] = UnitRow(bytes(r[0]), bytes(r[1]), r[2], r[3], r[4], r[5])
        self._docs: dict[bytes, dict] = {}
        self._children: dict[bytes, list[bytes]] = {}
        for row in self.rows.values():
            self._children.setdefault(row.container_id, []).append(row.unit_id)
        self._modules: dict[str, bytes] | None = None
        self._domain: dict[str, tuple[bool, dict, dict]] = {}

    # --- jednostki

    @property
    def version(self) -> str:
        return str(self.meta.get("_ProductVersion") or "")

    def raw(self, unit_id: bytes) -> bytes:
        return unit_file(self.mpr, unit_id).read_bytes()

    def doc(self, unit_id: bytes) -> dict:
        if unit_id not in self._docs:
            self._docs[unit_id] = decode(self.raw(unit_id))
        return self._docs[unit_id]

    def children(self, unit_id: bytes, containment: str | None = None) -> list[bytes]:
        kids = self._children.get(unit_id, [])
        if containment is None:
            return [k for k in kids if k != unit_id]
        return [k for k in kids if k != unit_id and self.rows[k].containment == containment]

    def by_containment(self, containment: str) -> list[bytes]:
        return [r.unit_id for r in self.rows.values() if r.containment == containment]

    # --- moduly, foldery, dokumenty

    @property
    def modules(self) -> dict[str, bytes]:
        if self._modules is None:
            self._modules = {}
            for uid in self.by_containment("Modules"):
                name = self.doc(uid).get("Name")
                if isinstance(name, str):
                    self._modules[name] = uid
        return self._modules

    def folders(self, module: str) -> dict[str, bytes]:
        """Foldery modulu: 'A/B' -> UnitID."""
        out: dict[str, bytes] = {}

        def visit(container: bytes, prefix: str) -> None:
            for uid in self.children(container, "Folders"):
                name = self.doc(uid).get("Name")
                if isinstance(name, str):
                    out[prefix + name] = uid
                    visit(uid, prefix + name + "/")

        if module in self.modules:
            visit(self.modules[module], "")
        return out

    def documents(self, module: str) -> dict[str, bytes]:
        """Wszystkie dokumenty modulu (takze w folderach): nazwa -> UnitID."""
        out: dict[str, bytes] = {}
        if module not in self.modules:
            return out
        containers = [self.modules[module], *self.folders(module).values()]
        for container in containers:
            for uid in self.children(container, "Documents"):
                name = self.doc(uid).get("Name")
                if isinstance(name, str):
                    out[name] = uid
        return out

    def find_document(self, qname: str, type_name: str | None = None) -> dict | None:
        module, _, name = qname.partition(".")
        uid = self.documents(module).get(name)
        if uid is None:
            return None
        doc = self.doc(uid)
        if type_name is not None and doc.get("$Type") != type_name:
            return None
        return doc

    def documents_of_type(self, type_name: str) -> list[bytes]:
        return [uid for uid in self.by_containment("Documents")
                if self.doc(uid).get("$Type") == type_name]

    # --- model domeny

    def _load_domain(self, module: str) -> tuple[bool, dict, dict]:
        if module in self._domain:
            return self._domain[module]
        entities: dict[str, Entity] = {}
        associations: dict[str, Association] = {}
        understood = False
        uid = self.modules.get(module)
        models = self.children(uid, "DomainModel") if uid is not None else []
        if len(models) == 1:
            dm = self.doc(models[0])
            if isinstance(dm.get("Entities"), list):
                understood = True
                by_id: dict[bytes, str] = {}
                for e in items(dm["Entities"]):
                    if not isinstance(e, dict) or not isinstance(e.get("Name"), str):
                        understood = False
                        continue
                    ent = Entity(module, e["Name"])
                    if not isinstance(e.get("Attributes"), list):
                        understood = False
                    for a in items(e.get("Attributes")):
                        if isinstance(a, dict) and isinstance(a.get("Name"), str):
                            ent.attributes.add(a["Name"])
                    gen = e.get("MaybeGeneralization")
                    if isinstance(gen, dict) and isinstance(gen.get("Generalization"), str):
                        ent.generalization = gen["Generalization"]
                    entities[ent.name] = ent
                    if is_guid(e.get("$ID")):
                        by_id[bytes(e["$ID"])] = ent.qname
                for key in ("Associations", "CrossAssociations"):
                    for a in items(dm.get(key)):
                        if not isinstance(a, dict) or not isinstance(a.get("Name"), str):
                            continue
                        parent = by_id.get(bytes(a["ParentPointer"])) if is_guid(a.get("ParentPointer")) else None
                        child = a.get("Child") if isinstance(a.get("Child"), str) else None
                        if child is None and is_guid(a.get("ChildPointer")):
                            child = by_id.get(bytes(a["ChildPointer"]))
                        associations[a["Name"]] = Association(module, a["Name"], parent or "", child or "")
        self._domain[module] = (understood, entities, associations)
        return self._domain[module]

    def domain_understood(self, module: str) -> bool:
        return self._load_domain(module)[0]

    def entities(self, module: str) -> dict[str, Entity]:
        return self._load_domain(module)[1]

    def associations(self, module: str) -> dict[str, Association]:
        return self._load_domain(module)[2]

    def entity(self, qname: str) -> Entity | None:
        module, _, name = qname.partition(".")
        return self.entities(module).get(name)

    def association(self, qname: str) -> Association | None:
        module, _, name = qname.partition(".")
        return self.associations(module).get(name)

    def has_attribute(self, entity_qname: str, attribute: str) -> bool | None:
        """True/False, a None gdy nie da sie tego stwierdzic (np. encja dziedziczy po module System)."""
        seen = set()
        current = entity_qname
        while current and current not in seen:
            seen.add(current)
            module = current.partition(".")[0]
            ent = self.entity(current)
            if ent is None:
                return None if (module not in self.modules or not self.domain_understood(module)) else False
            if attribute in ent.attributes:
                return True
            if not self.domain_understood(module):
                return None
            current = ent.generalization
        return False
