"""Syntetyczny projekt MPR v2 z wzorcowymi microflowami REF_..., do testow bez Mendixa.

UWAGA: to NIE jest zrodlo wiedzy o formacie dla generatora. Generator bierze strukture
wylacznie z wzorcow w projekcie uzytkownika. Ten plik odwzorowuje ksztalt dokumentow
zmierzony na projektach zapisanych przez Studio Pro 11.x (klucze i typy wartosci sa
porownywane z tests/data/real_shapes.json), zeby testy cwiczyly kod na realistycznych
danych. Dokumenty sa tu skladane recznie, niezaleznie od mxgen/build.py.
"""
from __future__ import annotations

import base64
import hashlib
import sqlite3
import uuid
from pathlib import Path

import bson
from bson.int64 import Int64

M = "MxGenTest"


def unit_path(root: Path, uid: bytes) -> Path:
    s = str(uuid.UUID(bytes_le=uid))
    return root / "mprcontents" / s[0:2] / s[2:4] / f"{s}.mxunit"


def content_hash(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def new_id() -> bytes:
    return uuid.uuid4().bytes_le


def tree_digest(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


# ----------------------------------------------------------------------------- elementy microflowa

def el(type_name: str, **fields) -> dict:
    """Element z $ID i $Type na poczatku i reszta pol alfabetycznie, jak w plikach Studio Pro."""
    return {"$ID": new_id(), "$Type": type_name, **dict(sorted(fields.items()))}


def dtype(kind: str, entity: str | None = None) -> dict:
    return el(f"DataTypes${kind}Type", **({"Entity": entity} if entity else {}))


def text_doc() -> dict:
    return el("Texts$Text", Items=[3, el("Texts$Translation", LanguageCode="en_US", Text="")])


def start(x=200, y=200) -> dict:
    return el("Microflows$StartEvent", RelativeMiddlePoint=f"{x};{y}", Size="20;20")


def end(x, y=200, value="") -> dict:
    return el("Microflows$EndEvent", Documentation="", RelativeMiddlePoint=f"{x};{y}",
              ReturnValue=value, Size="20;20")


def param(name: str, type_: dict, x=200, y=80) -> dict:
    return el("Microflows$MicroflowParameter", DefaultValue="", Documentation="",
              HasVariableNameBeenChanged=False, IsRequired=True, Name=name,
              RelativeMiddlePoint=f"{x};{y}", Size="30;30", VariableType=type_)


def activity(action: dict, x=400, y=200) -> dict:
    return el("Microflows$ActionActivity", Action=action, AutoGenerateCaption=True,
              BackgroundColor="Default", Caption="Activity", Disabled=False, Documentation="",
              RelativeMiddlePoint=f"{x};{y}", Size="120;60")


def flow(origin: dict, dest: dict, case: str | None = None, sides=(1, 3)) -> dict:
    case_value = el("Microflows$EnumerationCase", Value=case) if case else el("Microflows$NoCase")
    return el("Microflows$SequenceFlow", CaseValues=[2, case_value],
              DestinationConnectionIndex=Int64(sides[1]), DestinationPointer=dest["$ID"],
              IsErrorHandler=False,
              Line=el("Microflows$BezierCurve", DestinationControlVector="-30;0", OriginControlVector="30;0"),
              OriginConnectionIndex=Int64(sides[0]), OriginPointer=origin["$ID"])


def retrieve_db(var: str, entity: str, xpath="", single=False) -> dict:
    return el("Microflows$RetrieveAction", ErrorHandlingType="Rollback", ResultVariableName=var,
              RetrieveSource=el("Microflows$DatabaseRetrieveSource", Entity=entity,
                                NewSortings=el("Microflows$SortingsList", Sortings=[2]),
                                Range=el("Microflows$ConstantRange", SingleObject=single),
                                XpathConstraint=xpath))


def retrieve_assoc(var: str, association: str, start_var: str) -> dict:
    return el("Microflows$RetrieveAction", ErrorHandlingType="Rollback", ResultVariableName=var,
              RetrieveSource=el("Microflows$AssociationRetrieveSource", AssociationId=association,
                                StartVariableName=start_var))


def item(value: str, attribute="", association="") -> dict:
    return el("Microflows$ChangeActionItem", Association=association, Attribute=attribute,
              Type="Set", Value=value)


def create(var: str, entity: str, *items_: dict) -> dict:
    return el("Microflows$CreateChangeAction", Commit="No", Entity=entity, ErrorHandlingType="Rollback",
              Items=[2, *items_], RefreshInClient=False, VariableName=var)


def change(var: str, *items_: dict) -> dict:
    return el("Microflows$ChangeAction", ChangeVariableName=var, Commit="No", ErrorHandlingType="Rollback",
              Items=[2, *items_], RefreshInClient=False)


def commit(var: str) -> dict:
    return el("Microflows$CommitAction", CommitVariableName=var, ErrorHandlingType="Rollback",
              RefreshInClient=False, WithEvents=True)


def delete(var: str) -> dict:
    return el("Microflows$DeleteAction", DeleteVariableName=var, ErrorHandlingType="Rollback",
              RefreshInClient=False)


def var_create(name: str, type_: dict, value: str) -> dict:
    return el("Microflows$CreateVariableAction", ErrorHandlingType="Rollback", InitialValue=value,
              VariableName=name, VariableType=type_)


def var_set(name: str, value: str) -> dict:
    return el("Microflows$ChangeVariableAction", ChangeVariableName=name, ErrorHandlingType="Rollback",
              Value=value)


def call(microflow: str, result: str, **arguments: str) -> dict:
    mappings = [el("Microflows$MicroflowCallParameterMapping", Argument=v, Parameter=f"{microflow}.{k}")
                for k, v in arguments.items()]
    return el("Microflows$MicroflowCallAction", ErrorHandlingType="Rollback",
              MicroflowCall=el("Microflows$MicroflowCall", Microflow=microflow,
                               ParameterMappings=[2, *mappings], QueueSettings=None),
              ResultVariableName=result, UseReturnVariable=True)


def log(level: str, text: str, node="'MxGenTest'") -> dict:
    return el("Microflows$LogMessageAction", ErrorHandlingType="Rollback", IncludeLatestStackTrace=False,
              Level=level, MessageTemplate=el("Microflows$StringTemplate", Parameters=[2], Text=text),
              Node=node)


def split(expression: str, x=400, y=200, caption="") -> dict:
    return el("Microflows$ExclusiveSplit", Caption=caption, Documentation="", ErrorHandlingType="Rollback",
              RelativeMiddlePoint=f"{x};{y}", Size="90;60",
              SplitCondition=el("Microflows$ExpressionSplitCondition", Expression=expression))


def merge(x, y=200) -> dict:
    return el("Microflows$ExclusiveMerge", RelativeMiddlePoint=f"{x};{y}", Size="60;60")


def loop(iterator: str, list_var: str, inner: list, x=700, y=200, size="450;160") -> dict:
    return el("Microflows$LoopedActivity", Documentation="", ErrorHandlingType="Rollback",
              LoopSource=el("Microflows$IterableList", ListVariableName=list_var, VariableName=iterator),
              ObjectCollection=el("Microflows$MicroflowObjectCollection", Objects=[3, *inner]),
              RelativeMiddlePoint=f"{x};{y}", Size=size)


def continue_event(x, y) -> dict:
    return el("Microflows$ContinueEvent", RelativeMiddlePoint=f"{x};{y}", Size="20;20")


def microflow(uid: bytes, name: str, objects: list, flows: list, returns: dict | None = None) -> dict:
    return {
        "$ID": uid, "$Type": "Microflows$Microflow",
        "AllowConcurrentExecution": True, "AllowedModuleRoles": [1], "ApplyEntityAccess": False,
        "ConcurrencyErrorMicroflow": "", "ConcurrenyErrorMessage": text_doc(), "Documentation": "",
        "Excluded": False, "ExportLevel": "Hidden", "Flows": [3, *flows], "MarkAsUsed": False,
        "MicroflowActionInfo": None, "MicroflowReturnType": returns or dtype("Void"), "Name": name,
        "ObjectCollection": el("Microflows$MicroflowObjectCollection", Objects=[3, *objects]),
        "ReturnVariableName": "", "StableId": new_id(), "Url": "", "UrlSearchParameters": [1],
        "WorkflowActionInfo": None,
    }


def linear(uid: bytes, name: str, actions=(), params=(), returns=None, value="") -> dict:
    """start -> aktywnosci -> koniec, w jednej linii."""
    nodes = [start()] + [activity(a, 400 + 190 * i) for i, a in enumerate(actions)]
    nodes.append(end(400 + 190 * len(actions), value=value))
    flows = [flow(a, b) for a, b in zip(nodes, nodes[1:])]
    prms = [param(n, t, 200 + 150 * i) for i, (n, t) in enumerate(params)]
    return microflow(uid, name, [*prms, *nodes], flows, returns)


def microflow_doc(uid: bytes, name: str) -> dict:
    return linear(uid, name)


def order_param(module: str):
    return ("Order", dtype("Object", f"{module}.Order"))


def reference_docs(module: str = M) -> dict:
    """Nazwa wzorca -> funkcja (uid) -> dokument. Tresc zgodna z docs/wzorce.md."""
    order = f"{module}.Order"

    def decision(uid):
        s, sp, a, b, mg, e = start(), split("$Order/IsPaid"), activity(log("Info", "Oplacone"), 590), \
            activity(log("Warning", "Nieoplacone"), 400, 330), merge(780), end(970)
        flows = [flow(s, sp), flow(sp, a, "true"), flow(sp, b, "false", (2, 0)), flow(a, mg),
                 flow(b, mg, None, (1, 2)), flow(mg, e)]
        return microflow(uid, "REF_Decision", [param(*order_param(module)), s, sp, a, b, mg, e], flows)

    def loop_ref(uid):
        a, b = activity(log("Info", "A"), 130, 80), activity(log("Info", "B"), 320, 80)
        s, r, lp, e = start(), activity(retrieve_db("OrderList", order)), \
            loop("IteratorOrder", "OrderList", [a, b]), end(1100)
        return microflow(uid, "REF_Loop", [s, r, lp, e], [flow(s, r), flow(r, lp), flow(lp, e), flow(a, b)])

    def continue_ref(uid):
        sp, a, c = split("$IteratorOrder/IsPaid", 130, 80), activity(log("Info", "A"), 320, 80), \
            continue_event(130, 210)
        s, r, lp, e = start(), activity(retrieve_db("OrderList", order)), \
            loop("IteratorOrder", "OrderList", [sp, a, c], size="450;290"), end(1100)
        flows = [flow(s, r), flow(r, lp), flow(lp, e), flow(sp, a, "true"), flow(sp, c, "false", (2, 0))]
        return microflow(uid, "REF_Continue", [s, r, lp, e], flows)

    return {
        "REF_Empty": lambda u: linear(u, "REF_Empty"),
        "REF_Param": lambda u: linear(u, "REF_Param", params=[order_param(module)]),
        "REF_ParamTypes": lambda u: linear(u, "REF_ParamTypes", params=[
            ("Text", dtype("String")), ("Count", dtype("Integer")), ("Flag", dtype("Boolean")),
            ("Amount", dtype("Decimal")), ("When", dtype("DateTime")), ("Orders", dtype("List", order))],
            returns=dtype("Boolean"), value="true"),
        "REF_ReturnValue": lambda u: linear(u, "REF_ReturnValue", params=[order_param(module)], returns=dtype("Decimal"),
                                            value="$Order/Total"),
        "REF_RetrieveDbList": lambda u: linear(u, "REF_RetrieveDbList", [retrieve_db("OrderList", order)]),
        "REF_RetrieveDbFirst": lambda u: linear(u, "REF_RetrieveDbFirst",
                                                [retrieve_db("Order", order, single=True)]),
        "REF_RetrieveDbXPath": lambda u: linear(u, "REF_RetrieveDbXPath",
                                                [retrieve_db("OrderList", order, "[IsPaid = false()]")]),
        "REF_RetrieveAssoc": lambda u: linear(u, "REF_RetrieveAssoc", [
            retrieve_assoc("OrderLineList", f"{module}.OrderLine_Order", "Order")], params=[order_param(module)]),
        "REF_Create": lambda u: linear(u, "REF_Create", [create(
            "NewOrder", order, item("'A-1'", f"{order}.Number"), item("0", f"{order}.Total"))]),
        "REF_SetAssoc": lambda u: linear(u, "REF_SetAssoc", [create(
            "NewOrderLine", f"{module}.OrderLine", item("$Order", association=f"{module}.OrderLine_Order"))],
            params=[order_param(module)]),
        "REF_Change": lambda u: linear(u, "REF_Change", [change(
            "Order", item("10", f"{order}.Total"), item("true", f"{order}.IsPaid"))], params=[order_param(module)]),
        "REF_Commit": lambda u: linear(u, "REF_Commit", [commit("Order")], params=[order_param(module)]),
        "REF_Delete": lambda u: linear(u, "REF_Delete", [delete("Order")], params=[order_param(module)]),
        "REF_VarChange": lambda u: linear(u, "REF_VarChange", [
            var_create("Suma", dtype("Decimal"), "0"), var_set("Suma", "$Suma + 1")]),
        "REF_Call": lambda u: linear(u, "REF_Call", [
            call(f"{module}.REF_ReturnValue", "Wynik", Order="$Order")], params=[order_param(module)]),
        "REF_Log": lambda u: linear(u, "REF_Log", [log("Warning", "Brak linii")]),
        "REF_Decision": decision,
        "REF_Loop": loop_ref,
        "REF_Continue": continue_ref,
    }


# ----------------------------------------------------------------------------- model domeny i projekt

def entity(name: str, attributes: list[str], generalization: str = "") -> dict:
    gen = el("DomainModels$Generalization", Generalization=generalization) if generalization else \
        el("DomainModels$NoGeneralization", HasChangedByAttr=False, HasChangedDateAttr=False,
           HasCreatedDateAttr=False, HasOwnerAttr=False, Persistable=True)
    attrs = [el("DomainModels$Attribute", GUID=new_id(), Name=a,
                NewType=el("DomainModels$StringAttributeType", Length=Int64(200)),
                Value=el("DomainModels$StoredValue", DefaultValue="")) for a in attributes]
    return el("DomainModels$EntityImpl", AccessRules=[3], Attributes=[3, *attrs], Events=[3], GUID=new_id(),
              Image="", Indexes=[3], MaybeGeneralization=gen, Name=name, Source=None, ValidationRules=[3])


def association(name: str, parent: dict, child: dict) -> dict:
    return el("DomainModels$Association", ChildConnection="0;50", ChildPointer=child["$ID"],
              GUID=new_id(), Name=name, Owner="Default", ParentConnection="100;50",
              ParentPointer=parent["$ID"], Source=None, StorageFormat="Table", Type="Reference")


def domain_model_doc(uid: bytes, sales: bool = False) -> dict:
    if sales:
        order = entity("Order", ["Number", "Suma", "IsPaid"])
        line = entity("OrderLine", ["Opis", "Kwota"])
    else:
        order = entity("Order", ["Number", "Total", "IsPaid", "OrderDate"])
        line = entity("OrderLine", ["Description", "Amount", "Quantity"])
    return {"$ID": uid, "$Type": "DomainModels$DomainModel", "Annotations": [3],
            "Associations": [3, association("OrderLine_Order", line, order)], "CrossAssociations": [3],
            "Entities": [3, order, line]}


def build_project(root: Path, name: str = "Synth.mpr", microflows=None, module: str = M,
                  version: str = "10.24.0", mutate=None) -> dict:
    """Tworzy projekt z modulem wzorcow i modulem Sales. `mutate(doc)` pozwala zasymulowac inny ksztalt."""
    root.mkdir(parents=True, exist_ok=True)
    mpr = root / name
    units: dict[str, bytes] = {}
    rows = []

    def add(key: str, container: bytes | None, containment: str, make) -> bytes:
        uid = new_id()
        doc = make(uid)
        if mutate is not None:
            mutate(doc)
        data = bson.encode(doc)
        path = unit_path(root, uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        rows.append((uid, container if container is not None else uid, containment, 0, content_hash(data), ""))
        units[key] = uid
        return uid

    project = add("<project>", None, "", lambda u: {"$ID": u, "$Type": "Projects$Project", "IsSystemProject": False})

    def module_doc(mod_name):
        return lambda u: {"$ID": u, "$Type": "Projects$ModuleImpl", "AppStoreGuid": "", "FromAppStore": False,
                          "IsThemeModule": False, "Name": mod_name, "NewSortIndex": 1.0}

    mod = add(module, project, "Modules", module_doc(module))
    add("<domain>", mod, "DomainModel", lambda u: domain_model_doc(u))
    folder = add("Wzorce", mod, "Folders", lambda u: {"$ID": u, "$Type": "Projects$Folder", "Name": "Wzorce"})
    refs = reference_docs(module)
    for ref in (refs if microflows is None else microflows):
        add(ref, folder if ref == "REF_Log" else mod, "Documents", refs.get(ref) or (lambda u, n=ref: linear(u, n)))

    sales = add("Sales", project, "Modules", module_doc("Sales"))
    add("<sales-domain>", sales, "DomainModel", lambda u: domain_model_doc(u, sales=True))
    add("Sales/Procesy", sales, "Folders", lambda u: {"$ID": u, "$Type": "Projects$Folder", "Name": "Procesy"})
    add("SUB_Policz", sales, "Documents", lambda u: linear(
        u, "SUB_Policz", params=[("Zamowienie", dtype("Object", "Sales.Order")), ("Mnoznik", dtype("Decimal"))],
        returns=dtype("Decimal"), value="$Mnoznik"))
    add("SUB_Nic", sales, "Documents", lambda u: linear(u, "SUB_Nic"))

    con = sqlite3.connect(mpr)
    con.execute("CREATE TABLE _MetaData (_FormatVersion INTEGER, _ProductVersion TEXT, _BuildVersion TEXT, _SchemaHash TEXT)")
    con.execute("INSERT INTO _MetaData VALUES (2, ?, ?, '{SHA256}x')", (version, version))
    con.execute("CREATE TABLE Unit (UnitID BLOB PRIMARY KEY NOT NULL, ContainerID BLOB, ContainmentName TEXT, "
                "TreeConflict LONG, ContentsHash TEXT, ContentsConflicts TEXT)")
    con.executemany("INSERT INTO Unit VALUES (?, ?, ?, ?, ?, ?)", rows)
    con.execute("CREATE TABLE _Transaction (LastTransactionID TEXT)")
    con.execute("INSERT INTO _Transaction VALUES (?)", (str(uuid.uuid4()),))
    con.commit()
    con.close()
    (root / "mprcontents" / "mprname").write_bytes(name.encode("utf-8"))
    return {"mpr": mpr, "units": units, "root": root}
