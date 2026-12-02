# Projekt testowy i wzorcowe microflowy

Narzędzie nie zgaduje, jak Studio Pro zapisuje microflow. Uczy się tego z 19 małych wzorców, które
klikasz raz w projekcie testowym. To około godziny pracy w Studio Pro; wszystko zostaje na Twoim komputerze.

Projekt testowy ma być prywatny i pusty: żadnych danych firmowych ani modułów z projektu firmowego.

## 1. Projekt

1. Studio Pro 10.24 → nowa aplikacja (Blank Web App), np. `MxGenTest`, bez wysyłania do Team Servera.
2. Obok pliku `MxGenTest.mpr` musi leżeć folder `mprcontents/`. Jeśli go nie ma, projekt jest w starym
   formacie i trzeba go przekonwertować do MPR v2 (opcja w menu *File*; dokładna nazwa w 10.24 nie jest
   przeze mnie potwierdzona).
3. W katalogu projektu: `git init`, `git add -A`, `git commit -m "start"`. Każdy eksperyment da się wtedy cofnąć.

## 2. Moduł i model domeny

Moduł o nazwie **`MxGenTest`** (inną nazwę podasz przez `learn --module`).

| Encja | Atrybuty |
|---|---|
| `Order` | `Number` (String), `Total` (Decimal), `IsPaid` (Boolean), `OrderDate` (Date and time) |
| `OrderLine` | `Description` (String), `Amount` (Decimal), `Quantity` (Integer) |

Asocjacja **`OrderLine_Order`**: wiele `OrderLine` do jednego `Order` (przeciągnij od `OrderLine` do `Order`).

## 3. Wzorce

Wszystkie w module `MxGenTest`, nazwy dokładnie jak niżej (mogą leżeć w folderach). Tam, gdzie nie
podano ustawień, zostaw domyślne. **Nazwy zmiennych i wartości muszą być dokładnie takie jak w tabeli** –
po nich narzędzie rozpoznaje, które pole trzyma co. Nie dodawaj adnotacji ani dodatkowych elementów.

Nie musisz robić wszystkich naraz. Brak wzorca wyłącza tylko polecenia, które z niego korzystają;
`learn` wypisze, co jest dostępne. Minimum to `REF_Empty`.

| Wzorzec | Co wyklikać | Daje polecenia |
|---|---|---|
| `REF_Empty` | tylko start i koniec | każdy microflow |
| `REF_Param` | parametr `Order` typu `MxGenTest.Order`; bez aktywności | `param`, typ obiektowy |
| `REF_ParamTypes` | parametry: `Text` String, `Count` Integer/Long, `Flag` Boolean, `Amount` Decimal, `When` Date and time, `Orders` List of `Order`; typ zwracany Boolean, koniec zwraca `true` | typy proste i `list of` |
| `REF_ReturnValue` | parametr `Order`; typ zwracany Decimal, koniec zwraca `$Order/Total` | `returns`, `return wartość` |
| `REF_RetrieveDbList` | Retrieve z bazy: `Order`, wszystkie, bez XPath → zmienna `OrderList` | `retrieve X: list of ... from database` |
| `REF_RetrieveDbFirst` | Retrieve z bazy: `Order`, zakres *First* → zmienna `Order` | `retrieve X: Encja from database` |
| `REF_RetrieveDbXPath` | Retrieve z bazy: `Order`, wszystkie, XPath `[IsPaid = false()]` → `OrderList` | `where '[...]'` |
| `REF_RetrieveAssoc` | parametr `Order`; Retrieve po asocjacji `$Order/OrderLine_Order` → `OrderLineList` | `retrieve ... by association` |
| `REF_Create` | Create object `Order` → `NewOrder`; ustaw `Number` = `'A-1'` i `Total` = `0`; Commit: No | `create` z atrybutami |
| `REF_SetAssoc` | parametr `Order`; Create object `OrderLine` → `NewOrderLine`; ustaw tylko asocjację `OrderLine_Order` = `$Order` | asocjacja w `create` / `change` |
| `REF_Change` | parametr `Order`; Change object `$Order`: `Total` = `10`, `IsPaid` = `true`; Commit: No | `change` |
| `REF_Commit` | parametr `Order`; Commit `$Order` | `commit` |
| `REF_Delete` | parametr `Order`; Delete `$Order` | `delete` |
| `REF_VarChange` | Create variable `Suma`, Decimal, wartość `0`; potem Change variable `Suma` = `$Suma + 1` | `var`, `set` |
| `REF_Call` | parametr `Order`; Call microflow `REF_ReturnValue` z argumentem `Order` = `$Order`; wynik w zmiennej `Wynik` | `call` |
| `REF_Log` | Log message: poziom Warning, Log node name `'MxGenTest'`, tekst `Brak linii` | `log` |
| `REF_Decision` | parametr `Order`; decyzja z wyrażeniem `$Order/IsPaid`; true → Log info `'MxGenTest'` tekst `Oplacone`; false → Log warning `'MxGenTest'` tekst `Nieoplacone`; obie gałęzie łączy merge, za nim jeden koniec | `if` / `else` |
| `REF_Loop` | Retrieve z bazy wszystkich `Order` → `OrderList`; pętla po `$OrderList` (zmienna `IteratorOrder`); w pętli dwa Log message, poziom Info, `'MxGenTest'`, teksty `A` i `B`, **połączone przepływem** A → B | `loop` |
| `REF_Continue` | Retrieve z bazy wszystkich `Order` → `OrderList`; pętla po `$OrderList` (`IteratorOrder`); w pętli decyzja `$IteratorOrder/IsPaid`: true → Log info `'MxGenTest'` tekst `A`; false → zdarzenie **Continue** | `continue`, `if` na końcu pętli |

Zapisz wszystko (Ctrl+S), sprawdź, że Studio Pro nie pokazuje błędów, zrób commit w Gicie projektu i **zamknij Studio Pro**.

## 4. Nauka szablonów

W „Miniforge Prompt”, w katalogu repo:

```
set P=C:\sciezka\do\MxGenTest\MxGenTest.mpr
python -m mxgen doctor %P%
python -m mxgen learn %P%
```

`learn` tylko czyta projekt. Dla każdego wzorca wypisze jedną z trzech rzeczy:

- `[OK   ] ... nauczony i odtworzony 1:1` – narzędzie odtworzyło wzorzec ze skryptu i wynik jest
  identyczny z tym, co zapisało Studio Pro (pomijając identyfikatory, położenie i podpisy).
- `[UWAGA] ... odtworzenie rozni sie od wzorca: <pole>` – szablon działa, ale generowany element różni się
  od wzorca we wskazanym polu. Najczęściej wzorzec został wyklikany inaczej niż w tabeli. Polecenie jest
  dostępne; popraw wzorzec i uruchom `learn` jeszcze raz albo obejrzyj wynik w Studio Pro szczególnie uważnie.
- `[BRAK ] ... <powód>` – wzorca nie ma albo nie pasuje do opisu (np. `oczekiwano 'Suma', a w polu
  Action.VariableName jest 'Total'`). Polecenia z tego wzorca są niedostępne.

Po każdej zmianie wzorców uruchom `learn` ponownie. Szablony leżą w `local/templates.bson`.

## 5. Te same wzorce jako skrypty

Tak narzędzie odtwarza wzorce przy samokontroli (źródło: `mxgen/reference.py`). Przydaje się też jako
ściąga ze składni.

```
microflow MxGenTest.REF_ParamTypes
  param Text: String
  param Count: Integer
  param Flag: Boolean
  param Amount: Decimal
  param When: DateTime
  param Orders: list of MxGenTest.Order
  returns Boolean
  return true

microflow MxGenTest.REF_Create
  create NewOrder: MxGenTest.Order
    Number = 'A-1'
    Total = 0

microflow MxGenTest.REF_Decision
  param Order: MxGenTest.Order
  if $Order/IsPaid
    log info MxGenTest 'Oplacone'
  else
    log warning MxGenTest 'Nieoplacone'

microflow MxGenTest.REF_Loop
  retrieve OrderList: list of MxGenTest.Order from database
  loop IteratorOrder in $OrderList
    log info MxGenTest 'A'
    log info MxGenTest 'B'

microflow MxGenTest.REF_Continue
  retrieve OrderList: list of MxGenTest.Order from database
  loop IteratorOrder in $OrderList
    if $IteratorOrder/IsPaid
      log info MxGenTest 'A'
    else
      continue
```

## 6. Projekt firmowy

Szablony nauczone na projekcie testowym działają dla każdego projektu w **tej samej wersji** Studio Pro
(narzędzie porównuje wersję zapisaną w pliku `.mpr` i odmawia przy innej). Projekt firmowy nie musi
zawierać wzorców. Zanim go użyjesz: akceptacja lidera i IT, a pierwsze zapisy zawsze przez `build` i
obejrzenie kopii.
