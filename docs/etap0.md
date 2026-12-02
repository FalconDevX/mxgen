# Etap 0: instrukcja dla komputera z Mendixem

Cel: przynieść do repo prawdziwy projekt testowy i wyniki, które potwierdzą albo obalą
hipotezy z [`format.md`](format.md). Całość to około godziny klikania w Studio Pro i trzy polecenia.

**Repo jest publiczne.** Projekt testowy ma być pusty i prywatny: żadnych haseł, stałych z sekretami,
danych firmowych ani modułów skopiowanych z projektu firmowego.

## 0. Środowisko (raz)

```
conda env create -f environment.yml
conda activate mxgen
python -m pytest -m "not mendix"
```

Testy powinny przejść bez Mendixa. Jeśli `conda env create` jest niedostępne:
`conda install -c conda-forge pymongo lark pytest`.

## 1. Projekt testowy w Studio Pro 10.24

1. Nowa aplikacja (Blank Web App), nazwa np. `MxGenTest`, **bez** wysyłania do Team Servera.
2. Sprawdź, że obok `MxGenTest.mpr` jest folder `mprcontents/`. Jeśli go nie ma, projekt jest w starym
   formacie v1 – przekonwertuj go do MPR v2 (w menu *File* jest opcja konwersji formatu; jej dokładna
   nazwa w 10.24 nie jest potwierdzona, wpisz ją potem w `format.md`).
3. W katalogu projektu: `git init`, `git add -A`, `git commit -m "start"`. Dzięki temu każdy eksperyment da się cofnąć.

### Moduł i model domeny

Moduł o nazwie **`MxGenTest`** (nazwa ma znaczenie – szuka jej `verify_stage0.py`).

| Encja | Atrybuty |
|---|---|
| `Order` | `Number` (String), `Total` (Decimal), `IsPaid` (Boolean), `OrderDate` (Date and time) |
| `OrderLine` | `Description` (String), `Amount` (Decimal), `Quantity` (Integer) |

Asocjacja **`OrderLine_Order`**: wiele `OrderLine` do jednego `Order` (przeciągnij od `OrderLine` do `Order`).

### Wzorcowe microflowy

Każdy ma pokazać jeden typ elementu w najprostszej postaci. Nazwy dokładnie jak w tabeli, wszystkie
w module `MxGenTest`. Jeden z nich (dowolny) włóż do folderu, np. `Wzorce/REF_Log` – zobaczymy, jak zapisuje się folder.
Tam, gdzie nie podano ustawień, zostaw domyślne.

| Microflow | Zawartość |
|---|---|
| `REF_Empty` | tylko start i koniec |
| `REF_Param` | parametr `Order` typu `MxGenTest.Order`, bez aktywności |
| `REF_ParamTypes` | parametry: `Text` String, `Count` Integer, `Flag` Boolean, `Amount` Decimal, `When` Date and time, `Orders` List of `Order`; zwraca Boolean `true` |
| `REF_ReturnValue` | parametr `Order`; zwraca Decimal: `$Order/Total` |
| `REF_RetrieveDbList` | Retrieve z bazy: wszystkie `Order`, bez XPath → `OrderList` |
| `REF_RetrieveDbFirst` | Retrieve z bazy: `Order`, zakres *First* → `Order` |
| `REF_RetrieveDbXPath` | Retrieve z bazy: `Order`, XPath `[IsPaid = false()]` → `OrderList` |
| `REF_RetrieveAssoc` | parametr `Order`; Retrieve po asocjacji `OrderLine_Order` → `OrderLineList` |
| `REF_Create` | Create `Order` → `NewOrder`: `Number = 'A-1'`, `Total = 0` |
| `REF_Change` | parametr `Order`; Change object: `Total = 10`, `IsPaid = true`; bez commita |
| `REF_Commit` | parametr `Order`; Commit |
| `REF_Delete` | parametr `Order`; Delete |
| `REF_VarCreate` | Create variable `Suma` Decimal = `0` |
| `REF_VarChange` | Create variable `Suma` Decimal = `0`, potem Change variable `Suma` = `$Suma + 1` |
| `REF_VarTypes` | Create variable ×5: `S` String `'abc'`, `I` Integer `1`, `B` Boolean `true`, `D` Decimal `1.5`, `T` Date and time `[%CurrentDateTime%]` |
| `REF_Call` | parametr `Order`; Call microflow `REF_ReturnValue` (`Order = $Order`) → `Wynik` |
| `REF_Log` | Log message: poziom Warning, węzeł `'MxGenTest'`, tekst `Brak linii` |
| `REF_Decision` | parametr `Order`; decyzja `$Order/IsPaid`; true → Log info, false → Log warning; gałęzie łączy merge, potem jeden koniec |
| `REF_DecisionTwoEnds` | parametr `Order`, zwraca Decimal; decyzja `$Order/Total > 0`; true → koniec z `$Order/Total`, false → osobny koniec z `0` |
| `REF_Loop` | Retrieve wszystkich `Order` → `OrderList`; pętla `IteratorOrder` po `$OrderList`, w środku jeden Log message |
| `REF_Full` | przykład z planu (niżej) |

`REF_Full` – odpowiednik `ACT_PrzeliczZamowienie` z `PLAN.md`: parametr `Order`, zwraca Decimal;
Retrieve `OrderLineList` po asocjacji; decyzja `$OrderLineList = empty` → true: Log warning i koniec z `0`;
false: Create variable `Suma` Decimal = `0`; pętla po `$OrderLineList` z Change variable
`Suma = $Suma + $IteratorOrderLine/Amount`; Change `$Order` (`Total = $Suma`); Commit `$Order`; koniec z `$Suma`.

Zapisz wszystko (Ctrl+S), sprawdź, że Studio Pro nie pokazuje błędów, zrób commit w Gicie projektu.

## 2. Trzy eksperymenty (snapshot → zmiana → diff)

`explore.py snapshot` zapisuje stan tabel `.mpr` i listę plików projektu; niczego nie zmienia.
Pliki robocze trzymaj w `work/` (jest w `.gitignore`), a same wyniki diff zapisz do `fixtures/experiments/`.

Polecenia poniżej są w składni **cmd** (domyślnej w „Miniforge Prompt”), uruchamiane z katalogu repo:

```
set P=C:\sciezka\do\MxGenTest\MxGenTest.mpr
mkdir work
```

W PowerShellu zamiast tego: `$P = "C:\sciezka\do\MxGenTest\MxGenTest.mpr"` i dalej `$P` w miejscu `%P%`.
Katalog `fixtures\experiments` już jest w repo.

**A. Co zmienia edycja microflowa (hash).** Studio Pro zamknięte:

```
python explore.py snapshot %P% -o work\a0.json
```

Otwórz projekt, zmień tekst w `REF_Log` na `Brak linii 2`, zapisz, zamknij Studio Pro.

```
python explore.py snapshot %P% -o work\a1.json
python explore.py diff work\a0.json work\a1.json -o fixtures\experiments\A_edit_microflow.txt
```

**B. Plik blokady.** Otwórz projekt w Studio Pro i zostaw otwarty:

```
python explore.py snapshot %P% -o work\b_open.json
python explore.py diff work\a1.json work\b_open.json -o fixtures\experiments\B_lock_open.txt
```

Zamknij Studio Pro.

**C. Co zmienia dodanie nowego microflowa.** Otwórz projekt, dodaj pusty microflow `REF_New`
w module `MxGenTest`, zapisz, zamknij Studio Pro.

```
python explore.py snapshot %P% -o work\c1.json
python explore.py diff work\a1.json work\c1.json -o fixtures\experiments\C_new_microflow.txt
```

Ten diff to wzorzec dla etapu 3: pokazuje dokładnie, które wiersze i pliki zmienia Studio Pro, gdy
przybywa jednostka. `REF_New` może zostać w projekcie.

## 3. Weryfikacja i przeniesienie do repo

Studio Pro zamknięte:

```
python verify_stage0.py %P%
```

Skrypt: uruchamia `explore.py` (raport → `fixtures/explore_output.txt`), sprawdza listę wzorców,
uruchamia kontrolę spójności w Pythonie (→ `fixtures/integrity_baseline.json`), kopiuje model do
`fixtures/project/` i potwierdza, że oryginał jest bajt w bajt bez zmian.
Ścieżki lokalne są w zapisanych wynikach zamieniane na `<PROJECT>` i `<HOME>`.

**`mx.exe` nie jest potrzebny.** Skrypt spróbuje go uruchomić tylko wtedy, gdy go znajdzie, na kopii
projektu. Blokada AppLockera pojawi się jako `[INFO ] mx.exe zablokowany` i niczego nie przerywa.
Żeby w ogóle nie próbować: `python verify_stage0.py %P% --skip-mx`.

`[UWAGA] kontrola spojnosci (Python)` na projekcie prosto ze Studio Pro oznacza, że któraś reguła
albo hipoteza o formacie jest nietrafiona. To nie wina projektu: wypchnij wyniki, poprawię regułę.

Na koniec, w katalogu repo:

```
git add fixtures
git commit -m "Etap 0: projekt testowy i wyniki"
git push
```

Nowa sesja Claude Code: *„Dokończ etap 0 z docs/PLAN.md: uzupełnij docs/format.md na podstawie fixtures/”*.

## Kryterium etapu 0

- [ ] `verify_stage0.py` kończy się bez pozycji `BLAD`,
- [ ] w repo są `fixtures/project/`, `fixtures/explore_output.txt`, `fixtures/integrity_baseline.json`, `fixtures/experiments/`,
- [ ] w `docs/format.md` każda pozycja ⏳ jest zamieniona na ✅ albo ❌ (to robi Claude Code na podstawie fixtures),
- [ ] przeczytałeś `docs/format.md` sam – wszystko dalej na nim stoi.
