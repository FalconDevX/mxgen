"""Wzorcowe microflowy `REF_...` zapisane jako skrypty.

Te same skrypty sluza do dwoch rzeczy:
- opisuja, co uzytkownik ma wyklikac w Studio Pro (docs/wzorce.md),
- po nauce szablonow odtwarzamy z nich kazdy wzorzec i porownujemy z tym, co zapisalo
  Studio Pro (mxgen/selfcheck.py). Zgodnosc 1:1 jest dowodem, ze dane polecenie generuje
  dokladnie taka strukture, jaka tworzy Studio Pro.

`{M}` to nazwa modulu z wzorcami (domyslnie MxGenTest).
"""
from __future__ import annotations

SCRIPTS = {
    "REF_Empty": """
microflow {M}.REF_Empty
""",
    "REF_Param": """
microflow {M}.REF_Param
  param Order: {M}.Order
""",
    "REF_ParamTypes": """
microflow {M}.REF_ParamTypes
  param Text: String
  param Count: Integer
  param Flag: Boolean
  param Amount: Decimal
  param When: DateTime
  param Orders: list of {M}.Order
  returns Boolean
  return true
""",
    "REF_ReturnValue": """
microflow {M}.REF_ReturnValue
  param Order: {M}.Order
  returns Decimal
  return $Order/Total
""",
    "REF_RetrieveDbList": """
microflow {M}.REF_RetrieveDbList
  retrieve OrderList: list of {M}.Order from database
""",
    "REF_RetrieveDbFirst": """
microflow {M}.REF_RetrieveDbFirst
  retrieve Order: {M}.Order from database
""",
    "REF_RetrieveDbXPath": """
microflow {M}.REF_RetrieveDbXPath
  retrieve OrderList: list of {M}.Order from database where '[IsPaid = false()]'
""",
    "REF_RetrieveAssoc": """
microflow {M}.REF_RetrieveAssoc
  param Order: {M}.Order
  retrieve OrderLineList: list of {M}.OrderLine by association $Order/{M}.OrderLine_Order
""",
    "REF_Create": """
microflow {M}.REF_Create
  create NewOrder: {M}.Order
    Number = 'A-1'
    Total = 0
""",
    "REF_SetAssoc": """
microflow {M}.REF_SetAssoc
  param Order: {M}.Order
  create NewOrderLine: {M}.OrderLine
    OrderLine_Order = $Order
""",
    "REF_Change": """
microflow {M}.REF_Change
  param Order: {M}.Order
  change $Order
    Total = 10
    IsPaid = true
""",
    "REF_Commit": """
microflow {M}.REF_Commit
  param Order: {M}.Order
  commit $Order
""",
    "REF_Delete": """
microflow {M}.REF_Delete
  param Order: {M}.Order
  delete $Order
""",
    "REF_VarChange": """
microflow {M}.REF_VarChange
  var Suma: Decimal = 0
  set Suma = $Suma + 1
""",
    "REF_Call": """
microflow {M}.REF_Call
  param Order: {M}.Order
  call {M}.REF_ReturnValue(Order = $Order) -> Wynik
""",
    "REF_Log": """
microflow {M}.REF_Log
  log warning MxGenTest 'Brak linii'
""",
    "REF_Decision": """
microflow {M}.REF_Decision
  param Order: {M}.Order
  if $Order/IsPaid
    log info MxGenTest 'Oplacone'
  else
    log warning MxGenTest 'Nieoplacone'
""",
    "REF_Loop": """
microflow {M}.REF_Loop
  retrieve OrderList: list of {M}.Order from database
  loop IteratorOrder in $OrderList
    log info MxGenTest 'A'
    log info MxGenTest 'B'
""",
    "REF_Continue": """
microflow {M}.REF_Continue
  retrieve OrderList: list of {M}.Order from database
  loop IteratorOrder in $OrderList
    if $IteratorOrder/IsPaid
      log info MxGenTest 'A'
    else
      continue
""",
}


def script(name: str, module: str) -> str:
    return SCRIPTS[name].strip("\n").replace("{M}", module) + "\n"
