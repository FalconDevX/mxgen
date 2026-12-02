"""Syntetyczny "projekt MPR v2" do testowania mechaniki skryptow.

UWAGA: to NIE jest zrodlo wiedzy o formacie Mendixa. Struktura jest zbudowana
wedlug hipotez z docs/format.md tylko po to, zeby dalo sie przetestowac explore.py
bez prawdziwego projektu. Prawda o formacie pochodzi wylacznie z fixtures/project/
(kopii projektu zapisanego przez Studio Pro 10.24).
"""
from __future__ import annotations

import base64
import hashlib
import sqlite3
import uuid
from pathlib import Path

import bson


def unit_path(root: Path, uid: bytes) -> Path:
    s = str(uuid.UUID(bytes_le=uid))
    return root / "mprcontents" / s[0:2] / s[2:4] / f"{s}.mxunit"


def content_hash(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def new_id() -> bytes:
    return uuid.uuid4().bytes_le


def microflow_doc(uid: bytes, name: str) -> dict:
    start, end = new_id(), new_id()
    return {
        "$ID": uid,
        "$Type": "Microflows$Microflow",
        "Name": name,
        "Flows": [3, {
            "$ID": new_id(),
            "$Type": "Microflows$SequenceFlow",
            "OriginPointer": start,
            "DestinationPointer": end,
        }],
        "ObjectCollection": {
            "$ID": new_id(),
            "$Type": "Microflows$MicroflowObjectCollection",
            "Objects": [3,
                        {"$ID": start, "$Type": "Microflows$StartEvent",
                         "RelativeMiddlePoint": "100;200", "Size": "20;20"},
                        {"$ID": end, "$Type": "Microflows$EndEvent",
                         "RelativeMiddlePoint": "300;200", "Size": "20;20"}],
        },
        "Big": bson.int64.Int64(1),
        "Ratio": 1.5,
        "Flag": True,
    }


def domain_model_doc(uid: bytes, entities=("Order", "OrderLine"),
                     associations=("OrderLine_Order",)) -> dict:
    return {
        "$ID": uid,
        "$Type": "DomainModels$DomainModel",
        "Entities": [3, *({"$ID": new_id(), "$Type": "DomainModels$EntityImpl", "Name": e}
                          for e in entities)],
        "Associations": [3, *({"$ID": new_id(), "$Type": "DomainModels$Association", "Name": a}
                              for a in associations)],
    }


def build_project(root: Path, name: str = "Synth.mpr", microflows=("REF_Empty", "REF_Loop")) -> dict:
    """Tworzy projekt w `root`. Zwraca {'mpr': Path, 'units': {nazwa: uid}}."""
    root.mkdir(parents=True, exist_ok=True)
    mpr = root / name
    project_id, module_id, domain_id = new_id(), new_id(), new_id()
    docs = [
        (project_id, project_id, "", {"$ID": project_id, "$Type": "Projects$Project"}),
        (module_id, project_id, "Modules",
         {"$ID": module_id, "$Type": "Projects$ModuleImpl", "Name": "MxGenTest"}),
        (domain_id, module_id, "DomainModel", domain_model_doc(domain_id)),
    ]
    ids = {"MxGenTest": module_id}
    for mf in microflows:
        uid = new_id()
        ids[mf] = uid
        docs.append((uid, module_id, "Documents", microflow_doc(uid, mf)))

    con = sqlite3.connect(mpr)
    con.execute("create table _MetaData (_FormatVersion integer, _ProductVersion text, "
                "_BuildVersion text, _SchemaHash text)")
    con.execute("insert into _MetaData values (2, '10.24.0', '10.24.0', '{SHA256}synthetic')")
    con.execute("create table _Transaction (LastTransactionID text)")
    con.execute("insert into _Transaction values (?)", (str(uuid.uuid4()),))
    con.execute("create table Unit (UnitID blob primary key not null, ContainerID blob, "
                "ContainmentName text, TreeConflict long, ContentsHash text, "
                "ContentsConflicts text)")
    for uid, container, containment, doc in docs:
        data = bson.encode(doc)
        path = unit_path(root, uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        con.execute("insert into Unit values (?, ?, ?, 0, ?, '')",
                    (uid, container, containment, content_hash(data)))
    con.commit()
    con.close()
    # Prawdziwe projekty v2 maja tez plik mprcontents/mprname z nazwa pliku .mpr.
    (root / "mprcontents" / "mprname").write_bytes(name.encode("utf-8"))
    return {"mpr": mpr, "units": ids}


def tree_digest(root: Path) -> dict[str, str]:
    """sha256 kazdego pliku w drzewie - do asercji 'oryginal bajt w bajt bez zmian'."""
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}
