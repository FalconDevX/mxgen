#!/usr/bin/env python
"""explore.py - rozpoznanie formatu projektu Mendix (MPR v2). Etap 0 z docs/PLAN.md.

Skrypt TYLKO CZYTA. Plik .mpr jest kopiowany do katalogu tymczasowego i dopiero
kopia jest otwierana przez SQLite, wiec oryginal nie jest nawet dotykany przez
silnik bazy. Pliki .mxunit sa otwierane wylacznie w trybie 'rb'.

Uzycie:
    python explore.py Projekt.mpr -o fixtures/explore_output.txt
    python explore.py Projekt.mpr --dump REF_Empty --dump REF_Loop
    python explore.py snapshot Projekt.mpr -o przed.json
    python explore.py diff przed.json po.json

Wymaga tylko biblioteki standardowej; czesc BSON wymaga modulu `bson`
(pakiet pymongo z conda-forge) i jest pomijana, gdy go brakuje.
"""
from __future__ import annotations

import argparse
import base64
import collections
import contextlib
import datetime as dt
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

try:  # opcjonalne: bez bson dziala wszystko poza analiza zawartosci jednostek
    import bson
    from bson.int64 import Int64
except ImportError:  # pragma: no cover - zalezy od srodowiska
    bson = None
    Int64 = None

SKIP_DIRS = {".git", ".svn", "deployment", "node_modules"}
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")
HASH_ALGOS = ("md5", "sha1", "sha256", "sha384", "sha512")


# --------------------------------------------------------------------------- GUID-y

def guid_le(b: bytes) -> str:
    """16 bajtow -> tekst GUID w ukladzie .NET (pierwsze trzy pola little-endian)."""
    return str(uuid.UUID(bytes_le=bytes(b)))


def guid_be(b: bytes) -> str:
    """16 bajtow -> tekst GUID w ukladzie RFC 4122 (big-endian)."""
    return str(uuid.UUID(bytes=bytes(b)))


def fmt_value(v, maxlen: int = 80) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, (bytes, bytearray)):
        b = bytes(v)
        s = f"blob[{len(b)}] {b[:24].hex()}{'...' if len(b) > 24 else ''}"
        if len(b) == 16:
            s += f"  guid_le={guid_le(b)}"
        return s
    if isinstance(v, str):
        return repr(v if len(v) <= maxlen else v[:maxlen] + "...")
    return repr(v)


# --------------------------------------------------------------------------- raport

class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def h(self, title: str) -> None:
        self.lines += ["", "=" * 78, title, "=" * 78]

    def p(self, line: str = "") -> None:
        self.lines.append(line)

    def counter(self, c: collections.Counter, limit: int | None = None, indent: str = "  ") -> None:
        items = c.most_common(limit)
        if not items:
            self.p(f"{indent}(brak)")
        for key, n in items:
            self.p(f"{indent}{n:>7}  {key}")
        if limit is not None and len(c) > limit:
            self.p(f"{indent}   ...  (+{len(c) - limit} kolejnych pozycji)")

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


# --------------------------------------------------------------------------- SQLite

@contextlib.contextmanager
def open_mpr_copy(mpr: Path):
    """Kopiuje .mpr (i ewentualne pliki -wal/-shm/-journal) i otwiera KOPIE read-only."""
    with tempfile.TemporaryDirectory(prefix="mxgen-explore-") as tmp:
        dst = Path(tmp) / mpr.name
        shutil.copyfile(mpr, dst)
        for suffix in SQLITE_SIDECARS:
            side = mpr.with_name(mpr.name + suffix)
            if side.exists():
                shutil.copyfile(side, dst.with_name(dst.name + suffix))
        con = sqlite3.connect(f"{dst.as_uri()}?mode=ro", uri=True)
        try:
            yield con
        finally:
            con.close()


def table_names(con) -> list[str]:
    return [r[0] for r in con.execute(
        "select name from sqlite_master where type='table' order by name")]


def table_columns(con, table: str) -> list[tuple[str, str, int]]:
    """[(nazwa, typ, pk)]"""
    return [(r[1], r[2], r[5]) for r in con.execute(f'pragma table_info("{table}")')]


def load_rows(con, table: str) -> tuple[list[str], list[dict]]:
    """Wiersze tabeli jako slowniki. Duza kolumna Contents (MPR v1) jest zastepowana
    dlugoscia, zeby nie ladowac calego modelu do pamieci."""
    cols = [c[0] for c in table_columns(con, table)]
    select = []
    for c in cols:
        if c.lower() == "contents":
            select.append(f'length("{c}") as "{c}"')
        else:
            select.append(f'"{c}"')
    rows = [dict(zip(cols, r)) for r in con.execute(f'select {", ".join(select)} from "{table}"')]
    return cols, rows


# --------------------------------------------------------------------------- pliki

def list_project_files(project_dir: Path) -> tuple[list[Path], list[str]]:
    """Wszystkie pliki projektu poza SKIP_DIRS. Zwraca (pliki, pominiete_katalogi)."""
    files, skipped = [], []
    stack = [project_dir]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError as e:
            skipped.append(f"{d.relative_to(project_dir).as_posix()} (blad: {e})")
            continue
        for p in entries:
            if p.is_dir():
                if p.name in SKIP_DIRS:
                    skipped.append(p.relative_to(project_dir).as_posix() + "/")
                else:
                    stack.append(p)
            else:
                files.append(p)
    files.sort(key=lambda p: p.relative_to(project_dir).as_posix().lower())
    return files, skipped


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------- hipotezy

def match_unit_files(units: list[dict], files: list[Path], contents_root: Path):
    """H1: gdzie lezy plik dla danego UnitID. Zwraca (mapa uid->plik, statystyki)."""
    by_stem: dict[str, Path] = {}
    for f in files:
        by_stem.setdefault(f.stem.lower(), f)
    found, name_rule, dir_rule = {}, collections.Counter(), collections.Counter()
    missing, odd = [], []
    for u in units:
        uid = u.get("UnitID")
        if not isinstance(uid, bytes) or len(uid) != 16:
            name_rule["UnitID nie jest 16-bajtowym blobem"] += 1
            continue
        hit = None
        for label, s in (("guid_le (.NET / bytes_le)", guid_le(uid)),
                         ("guid_be (RFC 4122 / bytes)", guid_be(uid))):
            for dashes, variant in (("z myslnikami", s), ("bez myslnikow", s.replace("-", ""))):
                if variant in by_stem:
                    hit = (f"{label}, {dashes}", s, by_stem[variant])
                    break
            if hit:
                break
        if not hit:
            missing.append(guid_le(uid))
            continue
        label, s, f = hit
        found[uid] = f
        case = "male litery" if f.stem == f.stem.lower() else "WIELKIE/mieszane litery"
        name_rule[f"nazwa pliku = {label}, {case}, rozszerzenie {f.suffix}"] += 1
        dirs = tuple(x.lower() for x in f.relative_to(contents_root).parts[:-1])
        nodash = s.replace("-", "")
        if len(dirs) != 2:
            dir_rule[f"glebokosc katalogow = {len(dirs)} (oczekiwano 2)"] += 1
            odd.append(f.relative_to(contents_root).as_posix())
        elif dirs == (nodash[0:2], nodash[2:4]):
            dir_rule["xx/yy = znaki 1-2 i 3-4 tekstu GUID"] += 1
        elif dirs == (uid[0:1].hex(), uid[1:2].hex()):
            dir_rule["xx/yy = hex bajtow 0 i 1 surowego blobu UnitID"] += 1
        else:
            dir_rule["inna regula (patrz przyklady)"] += 1
            odd.append(f"{f.relative_to(contents_root).as_posix()}  <- guid {s}")
    known = set(found.values())
    # Sierota = plik .mxunit bez wiersza w Unit. Inne pliki (np. mprcontents/mprname
    # z nazwa pliku .mpr) nie sa jednostkami i nie podwazaja reguly sciezek.
    orphans = [f for f in files if f not in known and f.suffix.lower() == ".mxunit"]
    other = [f for f in files if f.suffix.lower() != ".mxunit"]
    return found, {"name_rule": name_rule, "dir_rule": dir_rule, "missing": missing,
                   "odd": odd, "orphans": orphans, "other": other}


def hash_forms(data: bytes):
    for algo in HASH_ALGOS:
        d = hashlib.new(algo, data).digest()
        yield f"{algo} / hex (male)", d.hex()
        yield f"{algo} / HEX (wielkie)", d.hex().upper()
        yield f"{algo} / base64", base64.b64encode(d).decode()
        yield f"{algo} / base64url", base64.urlsafe_b64encode(d).decode()
        yield f"{algo} / surowe bajty", d


def match_hash(stored, data: bytes) -> str | None:
    """H2: czy `stored` to znany skrot surowych bajtow pliku."""
    if stored is None or stored == "" or stored == b"":
        return None
    stored_text = stored.decode("ascii", "replace") if isinstance(stored, bytes) else str(stored)
    for label, form in hash_forms(data):
        if isinstance(form, bytes):
            if isinstance(stored, bytes) and stored == form:
                return label
        elif stored_text == form or stored_text.rstrip("=") == form.rstrip("="):
            return label
    return None


# --------------------------------------------------------------------------- BSON

def to_jsonable(v):
    """Czytelny JSON z zachowaniem informacji o typach BSON."""
    if isinstance(v, dict):
        return {k: to_jsonable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [to_jsonable(x) for x in v]
    if isinstance(v, (bytes, bytearray)):
        b = bytes(v)
        out = {"$binary": b.hex(), "subtype": getattr(v, "subtype", 0)}
        if len(b) == 16:
            out["guid_le"] = guid_le(b)
        return out
    if Int64 is not None and isinstance(v, Int64):
        return {"$int64": int(v)}
    if isinstance(v, (dt.datetime, dt.date)):
        return {"$date": v.isoformat()}
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return {"$repr": repr(v), "$pytype": type(v).__name__}


def bson_type_name(v) -> str:
    if isinstance(v, bool):
        return "bool"
    if Int64 is not None and isinstance(v, Int64):
        return "int64"
    if isinstance(v, int):
        return "int32"
    if isinstance(v, float):
        return "double"
    if isinstance(v, str):
        return "string"
    if isinstance(v, (bytes, bytearray)):
        return f"binary subtype {getattr(v, 'subtype', 0)} len {len(v)}"
    if isinstance(v, dict):
        return "document"
    if isinstance(v, list):
        return "array"
    if v is None:
        return "null"
    return type(v).__name__


class BsonStats:
    def __init__(self) -> None:
        self.value_types = collections.Counter()
        self.id_types = collections.Counter()
        self.array_first = collections.Counter()
        self.array_first_by_key = collections.Counter()
        self.guid_ref_keys = collections.Counter()
        self.nested_types = collections.Counter()

    def walk(self, node, key: str = "<root>") -> None:
        if isinstance(node, dict):
            t = node.get("$Type")
            if isinstance(t, str):
                self.nested_types[t] += 1
            for k, v in node.items():
                self.value_types[bson_type_name(v)] += 1
                if k == "$ID":
                    self.id_types[bson_type_name(v)] += 1
                elif isinstance(v, (bytes, bytearray)) and len(v) == 16:
                    self.guid_ref_keys[k] += 1
                self.walk(v, k)
        elif isinstance(node, list):
            if not node:
                first = "pusta tablica (bez znacznika)"
            elif isinstance(node[0], int) and not isinstance(node[0], bool):
                first = f"{bson_type_name(node[0])} {int(node[0])}"
            else:
                first = f"brak liczby na poczatku: {bson_type_name(node[0])}"
            self.array_first[first] += 1
            self.array_first_by_key[f"{key}: {first}"] += 1
            for item in node:
                if isinstance(item, (bytes, bytearray)) and len(item) == 16:
                    self.guid_ref_keys[f"{key}[]"] += 1
                self.walk(item, key)


def first_diff(a: bytes, b: bytes) -> int:
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))


# --------------------------------------------------------------------------- report

def cmd_report(mpr: Path, out_path: Path | None, dump_names: list[str], max_units: int) -> int:
    r = Report()
    project_dir = mpr.parent
    contents_root = project_dir / "mprcontents"

    r.h("0. Naglowek")
    r.p(f"explore.py, {dt.datetime.now().isoformat(timespec='seconds')}")
    bson_info = "BRAK - pomijam analize BSON"
    if bson:
        try:
            from importlib import metadata
            bson_info = f"z pymongo {metadata.version('pymongo')}"
        except Exception:  # noqa: BLE001 - wersja jest tylko informacyjna
            bson_info = "dostepny (wersja nieznana)"
    r.p(f"python {sys.version.split()[0]}, sqlite {sqlite3.sqlite_version}, bson {bson_info}")
    r.p(f"plik: {mpr.name}  ({mpr.stat().st_size} bajtow)")
    with open(mpr, "rb") as f:
        r.p(f"pierwsze 16 bajtow: {f.read(16)!r}")

    r.h("1. Katalog projektu (poziom glowny) - m.in. do wykrycia pliku blokady")
    for p in sorted(project_dir.iterdir(), key=lambda p: p.name.lower()):
        kind = "<DIR>" if p.is_dir() else str(p.stat().st_size)
        r.p(f"  {kind:>10}  {p.name}")
    locks = [p.name for p in project_dir.iterdir() if p.name.lower() == (mpr.name + ".lock").lower()]
    r.p(f"plik blokady {mpr.name}.lock: {'OBECNY ' + str(locks) if locks else 'brak'}  "
        f"(hipoteza: istnieje tylko, gdy Studio Pro ma projekt otwarty)")
    r.p(f"mprcontents/ istnieje: {contents_root.is_dir()}  "
        f"(brak = projekt w formacie MPR v1, plan zaklada v2)")

    with open_mpr_copy(mpr) as con:
        r.h("2. SQLite: ustawienia i schemat")
        for pragma in ("user_version", "application_id", "page_size", "journal_mode", "encoding"):
            try:
                r.p(f"  pragma {pragma} = {con.execute(f'pragma {pragma}').fetchone()[0]}")
            except sqlite3.Error as e:
                r.p(f"  pragma {pragma}: blad {e}")
        for typ, name, sql in con.execute(
                "select type, name, sql from sqlite_master order by type, name"):
            r.p(f"\n  [{typ}] {name}")
            for line in (sql or "(bez SQL)").splitlines():
                r.p(f"      {line}")

        r.h("3. Tabele: kolumny, liczba wierszy, przykladowe wiersze")
        loaded: dict[str, tuple[list[str], list[dict]]] = {}
        for t in table_names(con):
            cols = table_columns(con, t)
            names, rows = load_rows(con, t)
            loaded[t] = (names, rows)
            r.p(f"\n  tabela {t}: {len(rows)} wierszy")
            for name, typ, pk in cols:
                r.p(f"      kolumna {name:<22} typ {typ or '(brak)':<10} {'PK' if pk else ''}")
            sample = rows if len(rows) <= 12 and t != "Unit" else rows[:5]
            for i, row in enumerate(sample):
                r.p(f"      wiersz {i}:")
                for k, v in row.items():
                    r.p(f"          {k} = {fmt_value(v)}")

    if "Unit" not in loaded:
        r.h("BLAD: brak tabeli Unit - to nie wyglada na plik .mpr")
        return finish(r, out_path, 2)
    unit_cols, units = loaded["Unit"]

    r.h("4. Tabela Unit: przekroj")
    r.p(f"jednostek: {len(units)}; kolumny: {', '.join(unit_cols)}")
    if "ContainmentName" in unit_cols:
        r.p("ContainmentName (histogram):")
        r.counter(collections.Counter(str(u["ContainmentName"]) for u in units))
    ids = {u["UnitID"] for u in units if isinstance(u.get("UnitID"), bytes)}
    if "ContainerID" in unit_cols:
        roots = [u for u in units
                 if u["ContainerID"] not in ids or u["ContainerID"] == u["UnitID"]]
        r.p(f"korzenie (ContainerID == wlasny UnitID albo spoza tabeli): {len(roots)}")
        for u in roots[:5]:
            r.p(f"    UnitID={fmt_value(u['UnitID'])}  ContainerID={fmt_value(u['ContainerID'])}")
    for c in unit_cols:
        if c.lower() == "contents":
            nonempty = sum(1 for u in units if u[c])
            r.p(f"kolumna {c}: niepusta w {nonempty}/{len(units)} wierszach "
                f"(v2 => oczekiwane 0, tresc lezy w mprcontents/)")
        elif c not in ("UnitID", "ContainerID", "ContainmentName"):
            vals = collections.Counter(
                "NULL" if u[c] is None else type(u[c]).__name__ +
                (f"[{len(u[c])}]" if isinstance(u[c], (bytes, str)) else f"={u[c]}")
                for u in units)
            r.p(f"kolumna {c}: typy/dlugosci wartosci:")
            r.counter(vals, 6, "    ")

    r.h("5. mprcontents/: struktura plikow")
    files: list[Path] = []
    if contents_root.is_dir():
        files = sorted(p for p in contents_root.rglob("*") if p.is_file())
        shape = collections.Counter()
        for f in files:
            parts = f.relative_to(contents_root).parts
            dirs = "/".join(f"<{len(x)} zn.>" for x in parts[:-1])
            shape[f"{dirs}/<{len(f.stem)} zn.>{f.suffix}"] += 1
        r.p(f"plikow: {len(files)}; ksztalt sciezek:")
        r.counter(shape)
        r.p("przykladowe sciezki:")
        for f in files[:8]:
            r.p(f"    {f.relative_to(project_dir).as_posix()}  ({f.stat().st_size} B)")
    else:
        r.p("brak katalogu mprcontents/")

    r.h("6. HIPOTEZA H1: plik jednostki = mprcontents/xx/yy/<guid>.mxunit")
    found, h1 = match_unit_files(units, files, contents_root)
    r.p(f"jednostek z plikiem: {len(found)}/{len(units)}; bez pliku: {len(h1['missing'])}; "
        f"plikow .mxunit bez wiersza w Unit: {len(h1['orphans'])}")
    if h1["other"]:
        r.p(f"inne pliki w mprcontents/ (nie .mxunit, nie sa jednostkami): {len(h1['other'])}")
        for f in h1["other"][:10]:
            r.p(f"    {f.relative_to(project_dir).as_posix()}  ({f.stat().st_size} B)  "
                f"tresc: {f.read_bytes()[:80]!r}")
    r.p("regula nazwy pliku:")
    r.counter(h1["name_rule"])
    r.p("regula katalogow xx/yy:")
    r.counter(h1["dir_rule"])
    for label, items in (("jednostki bez pliku", h1["missing"]),
                         ("sciezki niepasujace do reguly", h1["odd"]),
                         ("pliki .mxunit bez wiersza w Unit",
                          [f.relative_to(project_dir).as_posix() for f in h1["orphans"]])):
        if items:
            r.p(f"{label} (pierwsze 10 z {len(items)}):")
            for x in items[:10]:
                r.p(f"    {x}")
    if found:
        uid, f = next(iter(found.items()))
        r.p(f"przyklad: UnitID blob {uid.hex()} -> {f.relative_to(project_dir).as_posix()}")
    verdict_h1 = (bool(units) and len(found) == len(units) and len(h1["name_rule"]) == 1
                  and len(h1["dir_rule"]) == 1 and not h1["orphans"])
    r.p("WYNIK H1: " + ("POTWIERDZONA (jedna spojna regula dla wszystkich jednostek)"
                        if verdict_h1 else "NIEJEDNOZNACZNA - patrz wyzej"))

    r.h("7. HIPOTEZA H2: kolumna z hashem = skrot surowych bajtow pliku .mxunit")
    hash_cols = [c for c in unit_cols if "hash" in c.lower()]
    if not hash_cols:
        r.p("brak kolumny z 'hash' w nazwie w tabeli Unit")
    for c in hash_cols:
        forms, nomatch = collections.Counter(), []
        for u in units:
            f = found.get(u.get("UnitID"))
            if f is None:
                continue
            m = match_hash(u[c], f.read_bytes())
            if m:
                forms[m] += 1
            else:
                nomatch.append(u)
        r.p(f"kolumna {c}: przykladowe wartosci:")
        for u in units[:3]:
            r.p(f"    {fmt_value(u[c], 120)}")
        r.p("  dopasowane algorytmy / kodowania:")
        r.counter(forms, indent="    ")
        r.p(f"  bez dopasowania: {len(nomatch)}")
        for u in nomatch[:5]:
            r.p(f"    {guid_le(u['UnitID'])}  {c}={fmt_value(u[c], 120)}")
        ok = len(forms) == 1 and not nomatch and bool(found)
        r.p(f"WYNIK H2 ({c}): " + (f"POTWIERDZONA: {next(iter(forms))}" if ok else
                                    "NIEPOTWIERDZONA - hash liczony inaczej albo z innych danych"))

    r.h("8. BSON: zawartosc jednostek")
    if bson is None:
        r.p("modul bson niedostepny (conda install -c conda-forge pymongo) - sekcje 8-11 pominiete")
    elif not found:
        r.p("brak plikow jednostek do analizy")
    else:
        report_bson(r, units, found, project_dir, dump_names, max_units)

    return finish(r, out_path, 0)


def report_bson(r: Report, units: list[dict], found: dict, project_dir: Path,
                dump_names: list[str], max_units: int) -> None:
    docs: dict[bytes, dict] = {}
    stats = BsonStats()
    top_types, id_vs_unit, framing = (collections.Counter() for _ in range(3))
    rt_ok, rt_bad, decode_err = 0, [], []
    for uid, f in found.items():
        data = f.read_bytes()
        declared = int.from_bytes(data[:4], "little") if len(data) >= 4 else -1
        framing["dlugosc z naglowka BSON == rozmiar pliku" if declared == len(data)
                else "naglowek BSON != rozmiar pliku"] += 1
        try:
            doc = bson.decode(data)
        except Exception as e:  # noqa: BLE001 - raportujemy kazdy blad dekodowania
            decode_err.append(f"{guid_le(uid)}: {type(e).__name__}: {e}")
            continue
        docs[uid] = doc
        top_types[str(doc.get("$Type"))] += 1
        stats.walk(doc)
        top_id = doc.get("$ID")
        if isinstance(top_id, (bytes, bytearray)):
            if bytes(top_id) == uid:
                id_vs_unit["$ID == UnitID bajt w bajt"] += 1
            elif bytes(top_id) == uuid.UUID(bytes_le=uid).bytes:
                id_vs_unit["$ID == UnitID po zamianie kolejnosci bajtow (le<->be)"] += 1
            else:
                id_vs_unit["$ID != UnitID"] += 1
        else:
            id_vs_unit[f"$ID ma typ {bson_type_name(top_id)}"] += 1
        try:
            again = bson.encode(doc)
        except Exception as e:  # noqa: BLE001
            rt_bad.append(f"{guid_le(uid)} {doc.get('$Type')}: encode: {type(e).__name__}: {e}")
            continue
        if again == data:
            rt_ok += 1
        else:
            rt_bad.append(f"{guid_le(uid)} {doc.get('$Type')}: {len(data)} B -> {len(again)} B, "
                          f"pierwsza roznica na bajcie {first_diff(data, again)}")

    r.p(f"zdekodowano {len(docs)}/{len(found)} jednostek; bledy dekodowania: {len(decode_err)}")
    for e in decode_err[:10]:
        r.p(f"    {e}")
    r.p("ramka pliku:")
    r.counter(framing)
    r.p("$Type na najwyzszym poziomie (typ jednostki):")
    r.counter(top_types, 60)
    r.p("$ID najwyzszego poziomu a UnitID z SQLite:")
    r.counter(id_vs_unit)
    r.p("typ wartosci pola $ID (wszystkie poziomy)  [HIPOTEZA H4: GUID = binary, jaki subtype]:")
    r.counter(stats.id_types)
    r.p("pola (poza $ID) trzymajace 16-bajtowy binary = wskazniki po ID (top 40):")
    r.counter(stats.guid_ref_keys, 40)
    r.p("typy wartosci BSON w calym projekcie:")
    r.counter(stats.value_types, 30)
    r.p("pierwszy element tablic  [HIPOTEZA H3: tablice zaczynaja sie liczba-znacznikiem]:")
    r.counter(stats.array_first)
    r.p("znacznik wg nazwy pola (top 60):")
    r.counter(stats.array_first_by_key, 60)
    r.p(f"ROUND-TRIP bson.decode -> bson.encode (zapowiedz etapu 2): "
        f"identyczne {rt_ok}, rozne {len(rt_bad)}")
    for e in rt_bad[:15]:
        r.p(f"    {e}")

    r.h("9. Jednostki: sciezka w drzewie, typ, nazwa")
    parent = {u["UnitID"]: u.get("ContainerID") for u in units}
    containment = {u["UnitID"]: u.get("ContainmentName") for u in units}

    def unit_path(uid: bytes) -> str:
        # Nienazwane kontenery (np. korzen projektu) sa pomijane w sciezce.
        leaf, parts, seen = uid, [], set()
        while uid in docs and uid not in seen:
            seen.add(uid)
            name = docs[uid].get("Name")
            if name is not None:
                parts.append(str(name))
            elif uid == leaf:
                parts.append(f"<{docs[uid].get('$Type')}>")
            uid = parent.get(uid)
        return "/".join(reversed(parts))

    listing = sorted(((unit_path(uid), uid) for uid in docs), key=lambda x: x[0].lower())
    for path, uid in listing[:max_units]:
        r.p(f"  {path:<60} {docs[uid].get('$Type')}  [{containment.get(uid)}]  {guid_le(uid)}")
    if len(listing) > max_units:
        r.p(f"  ... (+{len(listing) - max_units}; zwieksz --max-units)")

    r.h("10. Microflowy: typy elementow w srodku")
    flows = [(p, uid) for p, uid in listing
             if str(docs[uid].get("$Type", "")).endswith("$Microflow")]
    r.p(f"microflowow: {len(flows)}")
    for path, uid in flows[:max_units]:
        s = BsonStats()
        s.walk(docs[uid])
        inner = ", ".join(f"{t.split('$')[-1]}x{n}" for t, n in sorted(s.nested_types.items()))
        r.p(f"  {path}")
        r.p(f"      {inner}")

    wanted = list(dump_names)
    if wanted:
        r.h(f"11. Zrzut jednostek: {', '.join(wanted)}")
    elif flows:
        path, uid = min(flows, key=lambda x: found[x[1]].stat().st_size)
        wanted = [str(docs[uid].get("Name"))]
        r.h(f"11. Zrzut najmniejszego microflowa ({path}) jako JSON")
    for uid, doc in docs.items():
        if doc.get("Name") in wanted:
            r.p(f"--- {unit_path(uid)}  ({found[uid].relative_to(project_dir).as_posix()})")
            r.p(json.dumps(to_jsonable(doc), indent=2, ensure_ascii=False))


def finish(r: Report, out_path: Path | None, code: int) -> int:
    text = r.text()
    sys.stdout.write(text)
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"\nraport zapisany: {out_path}", file=sys.stderr)
    return code


# --------------------------------------------------------------------------- snapshot / diff

def jsonable_cell(v):
    if isinstance(v, (bytes, bytearray)):
        return "hex:" + bytes(v).hex()
    return v


def studio_pro_processes():
    """Nazwy dzialajacych procesow Studio Pro / Mendix (systemowy tasklist.exe)."""
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return f"nie udalo sie odczytac listy procesow: {e}"
    return sorted({line.split('","')[0].strip('"') for line in out.splitlines()
                   if "studiopro" in line.lower() or "mendix" in line.lower()})


def take_snapshot(mpr: Path) -> dict:
    project_dir = mpr.parent
    snap: dict = {"mpr": mpr.name, "taken_at": dt.datetime.now().isoformat(timespec="seconds"),
                  "processes": studio_pro_processes(), "tables": {}, "files": {}}
    try:
        with open_mpr_copy(mpr) as con:
            for t in table_names(con):
                _, rows = load_rows(con, t)
                snap["tables"][t] = [{k: jsonable_cell(v) for k, v in row.items()} for row in rows]
    except (OSError, sqlite3.Error) as e:
        snap["mpr_read_error"] = f"{type(e).__name__}: {e}"
    files, skipped = list_project_files(project_dir)
    snap["skipped_dirs"] = skipped
    for f in files:
        rel = f.relative_to(project_dir).as_posix()
        try:
            st = f.stat()
            entry = {"size": st.st_size, "mtime": int(st.st_mtime)}
            if rel.startswith("mprcontents/") or f.name.startswith(mpr.name):
                entry["sha256"] = sha256_file(f)
        except OSError as e:
            entry = {"error": f"{type(e).__name__}: {e}"}
        snap["files"][rel] = entry
    return snap


def diff_snapshots(a: dict, b: dict) -> list[str]:
    out = [f"A: {a.get('taken_at')}  procesy: {a.get('processes')}",
           f"B: {b.get('taken_at')}  procesy: {b.get('processes')}"]
    for side, s in (("A", a), ("B", b)):
        if "mpr_read_error" in s:
            out.append(f"{side}: BLAD ODCZYTU .mpr: {s['mpr_read_error']}")
    out += ["", "== pliki =="]
    fa, fb = a["files"], b["files"]
    n = len(out)
    for rel in sorted(set(fa) | set(fb)):
        if rel not in fa:
            out.append(f"  + {rel}  {fb[rel]}")
        elif rel not in fb:
            out.append(f"  - {rel}  {fa[rel]}")
        else:
            x, y = fa[rel], fb[rel]
            if (x.get("sha256"), x.get("size"), x.get("error")) != \
                    (y.get("sha256"), y.get("size"), y.get("error")):
                out.append(f"  * {rel}  {x} -> {y}")
            elif x.get("mtime") != y.get("mtime") and "sha256" in x:
                out.append(f"  ~ {rel}  (tylko mtime)")
    if len(out) == n:
        out.append("  (bez zmian)")
    if "mpr_read_error" in a or "mpr_read_error" in b:
        out += ["", "== tabele == pominiete: pliku .mpr nie dalo sie odczytac po jednej ze stron"]
        return out
    for t in sorted(set(a["tables"]) | set(b["tables"])):
        out += ["", f"== tabela {t} =="]
        n = len(out)
        ra, rb = a["tables"].get(t, []), b["tables"].get(t, [])
        if any("UnitID" in rows[0] for rows in (ra, rb) if rows):
            da, db = {row["UnitID"]: row for row in ra}, {row["UnitID"]: row for row in rb}
            for k in sorted(set(da) | set(db)):
                if k not in da:
                    out.append(f"  + {db[k]}")
                elif k not in db:
                    out.append(f"  - {da[k]}")
                elif da[k] != db[k]:
                    out.append(f"  * UnitID={k}")
                    for col in da[k]:
                        if da[k][col] != db[k].get(col):
                            out.append(f"        {col}: {da[k][col]!r} -> {db[k].get(col)!r}")
        else:
            sa = collections.Counter(json.dumps(row, sort_keys=True) for row in ra)
            sb = collections.Counter(json.dumps(row, sort_keys=True) for row in rb)
            out += [f"  - {row}" for row in sorted((sa - sb).elements())]
            out += [f"  + {row}" for row in sorted((sb - sa).elements())]
        if len(out) == n:
            out.append("  (bez zmian)")
    return out


# --------------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv and argv[0] not in ("report", "snapshot", "diff", "-h", "--help"):
        argv.insert(0, "report")

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rp = sub.add_parser("report", help="pelny raport o formacie (domyslne polecenie)")
    rp.add_argument("mpr", type=Path)
    rp.add_argument("-o", "--out", type=Path, help="zapisz raport takze do pliku (UTF-8)")
    rp.add_argument("--dump", action="append", default=[], metavar="NAZWA",
                    help="zrzuc jednostke o tej nazwie jako JSON (mozna powtarzac)")
    rp.add_argument("--max-units", type=int, default=400)
    sp = sub.add_parser("snapshot", help="zapisz stan rejestru jednostek i plikow do JSON")
    sp.add_argument("mpr", type=Path)
    sp.add_argument("-o", "--out", type=Path, required=True)
    dp = sub.add_parser("diff", help="porownaj dwa snapshoty")
    dp.add_argument("a", type=Path)
    dp.add_argument("b", type=Path)
    dp.add_argument("-o", "--out", type=Path)
    args = ap.parse_args(argv)

    if args.cmd == "diff":
        lines = diff_snapshots(json.loads(args.a.read_text(encoding="utf-8")),
                               json.loads(args.b.read_text(encoding="utf-8")))
        text = "\n".join(lines) + "\n"
        sys.stdout.write(text)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        return 0

    mpr = args.mpr.resolve()
    if not mpr.is_file():
        print(f"nie ma pliku: {mpr}", file=sys.stderr)
        return 2
    if args.cmd == "snapshot":
        snap = take_snapshot(mpr)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"snapshot zapisany: {args.out}  (pliki: {len(snap['files'])}, "
              f"tabele: {', '.join(snap['tables']) or 'BRAK'}, procesy: {snap['processes']})")
        return 0
    return cmd_report(mpr, args.out, args.dump, args.max_units)


if __name__ == "__main__":
    raise SystemExit(main())
