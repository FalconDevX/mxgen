# Format projektu Mendix (MPR v2): stan wiedzy

> **Status: wiedza ze źródeł publicznych, niepotwierdzona na projekcie 10.24.**
> Wszystko poniżej pochodzi z kodu mxcli i z projektów Mendix 11.x, a nie z projektu zapisanego przez
> Studio Pro 10.24. Danych z projektu docelowego nie wolno wysyłać do repo, więc kolumny „U nas” nikt
> tutaj nie uzupełni. **Kod zapisujący nie przyjmuje tych ustaleń na wiarę**: przed każdym zapisem
> sprawdza je na projekcie, na którym pracuje (`python -m mxgen doctor`, bramki w `mxgen/apply.py`),
> a kształt microflowa bierze z wzorców z tego projektu (`python -m mxgen learn`, [`wzorce.md`](wzorce.md)).

Źródła i oznaczenia:

- **[SRC]** przeczytane w kodzie [mxcli](https://github.com/mendixlabs/mxcli) (Go, commit `4097228b`) – ścieżki plików podane przy ustaleniach.
- **[FIX]** zmierzone na projektach testowych dołączonych do repo mxcli (Mendix **11.6–11.14**, jeden projekt v1 w 9.24). **Żaden nie jest w wersji 10.24.**
- **[DOC]** dokumentacja Mendixa ([mx command-line tool](https://docs.mendix.com/refguide/mx-command-line-tool/)).
- ⏳ = niepotwierdzone na 10.24 (sprawdza to u Ciebie `doctor` albo `learn`), ❌ = obalone.

Kodu mxcli nie kopiujemy; służy tylko do sprawdzania własnych ustaleń.

## 1. Plik `.mpr` (SQLite): rejestr jednostek

Schemat zmierzony na trzech projektach v2 **[FIX]**:

```sql
CREATE TABLE _MetaData (_FormatVersion INTEGER, _ProductVersion TEXT, _BuildVersion TEXT, _SchemaHash TEXT)
CREATE TABLE Unit (UnitID BLOB PRIMARY KEY NOT NULL, ContainerID BLOB, ContainmentName TEXT,
                   TreeConflict LONG, ContentsHash TEXT, ContentsConflicts TEXT)
CREATE TABLE _Transaction (LastTransactionID TEXT)
```

| Ustalenie | Źródło | Nasz projekt 10.24 |
|---|---|---|
| Tabele `_MetaData`, `Unit`, `_Transaction` o schemacie jak wyżej | FIX | ⏳ sekcje 2–3 raportu |
| `_MetaData`: jeden wiersz, np. `(2, '11.13.0', '11.13.0', '{SHA256}…')` | FIX | ⏳ |
| `_Transaction`: jeden wiersz, GUID tekstowo (małe litery, myślniki) | FIX | ⏳ |
| `TreeConflict = 0`, `ContentsConflicts = ''` (pusty tekst, nie NULL) w każdym wierszu | FIX | ⏳ sekcja 4 |
| Korzeń projektu: `ContainerID == UnitID`, `ContainmentName = ''` | FIX | ⏳ sekcja 4 |
| `journal_mode = delete`, `user_version = 0` | FIX | ⏳ sekcja 2 |
| v1 różni się: kolumna `Unit.Contents BLOB`, brak `_FormatVersion`, brak `_Transaction` | FIX (9.24) | nie dotyczy |
| v2 rozpoznajemy po katalogu `mprcontents/` obok `.mpr` (v2 = Mendix ≥ 10.18) | SRC `modelsdk/mpr/reader.go:180-249` | ⏳ |

### `ContainmentName`: gdzie jednostka siedzi w rodzicu

| Jednostka | `ContainerID` | `ContainmentName` | Źródło |
|---|---|---|---|
| moduł | korzeń projektu | `Modules` | SRC |
| folder | moduł albo folder | `Folders` | SRC `folder_write.go:35` |
| microflow (i inne dokumenty) | moduł **albo** folder | `Documents` | SRC + FIX |
| model domeny | moduł | `DomainModel` | FIX |
| inne widziane | | `ModuleSecurity`, `ModuleSettings`, `ProjectDocuments`, `ProjectConversion` | FIX |

Przynależność do kontenera zapisana jest **tylko** w wierszu `Unit`; jednostka-rodzic
(moduł, folder) nie zawiera listy dzieci, więc przy dodawaniu microflowa nie trzeba jej zmieniać. ⏳ (eksperyment C)

## 2. Ścieżka pliku jednostki

`mprcontents/xx/yy/<guid>.mxunit`, gdzie:

- `<guid>` = `str(uuid.UUID(bytes_le=UnitID))` – małe litery, z myślnikami,
- `xx` = znaki 0–1 tekstu GUID, `yy` = znaki 2–3 tekstu GUID.

Przykład **[FIX]**: blob `fadf10bfff6188428a63d53ae4522615` → `mprcontents/bf/10/bf10dffa-61ff-4288-8a63-d53ae4522615.mxunit`.

Źródło: SRC `modelsdk/mpr/contents_hash.go:66-69`, FIX 369/369 plików. Nasz projekt: ⏳ sekcja 6 raportu („WYNIK H1”).

W `mprcontents/` leży też plik **`mprname`** (bez rozszerzenia): sama nazwa pliku `.mpr` jako tekst,
bez znaku końca linii, np. `PedApp.mpr`. Nie jest jednostką i nie ma wiersza w `Unit`.
Zmierzone naszym `explore.py` na trzech projektach z repo mxcli (11.6–11.14). ⏳ u nas.
Wniosek praktyczny: kopia projektu musi zachować nazwę pliku `.mpr` (i robi to – `projcopy`).

## 3. GUID-y i odwołania

| Ustalenie | Źródło | Nasz projekt 10.24 |
|---|---|---|
| 16 bajtów w układzie .NET (pierwsze trzy pola little-endian) = Python `bytes_le` | SRC `reader.go:578`, `writer_core.go:505` | ⏳ sekcja 6 |
| W BSON `$ID` i wskaźniki po ID (`OriginPointer`, `DestinationPointer`, `StableId`) to binary **subtype 0**, 16 bajtów – te same bajty co w SQLite | SRC `writer_core.go:22-34`, FIX | ⏳ sekcja 8 |
| `$ID` najwyższego poziomu == `UnitID` bajt w bajt | FIX 369/369 | ⏳ sekcja 8 |
| Odwołania po nazwie to zwykłe stringi z nazwą kwalifikowaną | FIX | ⏳ zrzuty |
| Nowe ID to losowe UUID v4 | SRC `writer_core.go:446` | – |
| Dwa elementy z tym samym `$ID` psują cały projekt (nie da się go otworzyć) | SRC `writer_core.go:673` | – (pilnować w etapie 3) |

Przykłady odwołań po nazwie **[FIX]**: `Entity: "System.User"`, `Attribute: "System.User.Password"`,
`Microflow: "Mod.SUB_X"`, `Parameter: "Mod.SUB_X.Feedback"`,
`AssociationId: "Mod.A_B"` (string mimo nazwy klucza), `AllowedModuleRoles: [1, "Mod.Role"]`.

## 4. `ContentsHash` i księgowość przy zapisie

| Ustalenie | Źródło | Nasz projekt 10.24 |
|---|---|---|
| `ContentsHash = base64(sha256(całe bajty pliku .mxunit))` | SRC `contents_hash.go:60-63`, FIX 369/369 i 22/22 | ⏳ sekcja 7 („WYNIK H2”) |
| Po każdym zapisie mxcli ustawia `_Transaction.LastTransactionID` na nowy UUID v4 (tekst); Studio Pro używa tego do wykrywania zmian z zewnątrz | SRC `writer_core.go:543` | ⏳ eksperymenty A i C |
| Poza tym nic: `_MetaData` bez zmian, żadnych liczników | SRC | ⏳ eksperyment C |

Kolejność dodawania jednostki w mxcli **[SRC `writer_core.go:575-664`]**: sprawdzenie blokady i
duplikatów `$ID` → utworzenie `mprcontents/xx/yy` → zapis pliku → `INSERT INTO Unit (…) VALUES (?, ?, ?, 0, ?, '')`
→ `UPDATE _Transaction`. mxcli **nie** używa do tego transakcji SQL; my w etapie 7 użyjemy.

## 5. BSON: tablice, liczby, kolejność kluczy

| Ustalenie | Źródło | Nasz projekt 10.24 |
|---|---|---|
| Pierwszy element każdej tablicy to int32 – **znacznik typu listy**, a nie liczba elementów. Pusta lista to `[znacznik]` | SRC `modelsdk/codec/encoder.go:396-414`, FIX | ⏳ sekcja 8 („HIPOTEZA H3”) |
| Znacznik 3: `Flows`, `Objects`, `Texts$Text.Items` | FIX | ⏳ „znacznik wg nazwy pola” |
| Znacznik 2: `CaseValues`, `Items` (Change/CreateChange), `ParameterMappings`, `Sortings`, `Parameters` szablonów | FIX | ⏳ |
| Znacznik 1: listy stringów-odwołań, np. `AllowedModuleRoles`, `UrlSearchParameters` | SRC `property/reference.go:39`, FIX | ⏳ |
| Właściwości całkowite to **int64** (np. `OriginConnectionIndex`); int32 są tylko znaczniki | SRC `property/primitive.go:42-55`, FIX | ⏳ „typy wartości BSON” |
| Kolejność kluczy: `$ID`, `$Type`, potem alfabetycznie bez rozróżniania wielkości liter | SRC `modelsdk/canon/keyorder.go:28-49`, FIX | ⏳ zrzuty |

Uwaga: dokumentacja mxcli (`docs/05-mdl-specification/10-bson-mapping.md:130`) twierdzi, że
prefiks tablicy to liczba elementów. Kod i pomiary temu przeczą – wierzymy pomiarom.

Konsekwencja dla Pythona: `bson.decode` zwraca int32 jako `int`, a int64 jako `bson.int64.Int64`.
Round-trip zachowuje typy tylko wtedy, gdy nowe wartości tworzymy świadomie jako `Int64`
albo `int` (etap 2 i szablony z etapu 4).

## 6. Kształt microflowa (zmierzony na 11.13 – nie 10.24!)

To jest mapa orientacyjna. **Szablony powstają wyłącznie z wzorców `REF_...` w projekcie użytkownika**
(`learn`); nazwy pól z tej sekcji są w kodzie tylko podpowiedzią, gdzie szukać wartości znanej z wzorca.

Najwyższy poziom `Microflows$Microflow` **[FIX]**: `$ID`, `$Type`, `AllowConcurrentExecution`,
`AllowedModuleRoles` (`[1]`), `ApplyEntityAccess`, `ConcurrencyErrorMicroflow`,
`ConcurrenyErrorMessage` (literówka Mendixa), `Documentation`, `Excluded`, `ExportLevel`,
`Flows` (`[3, …]`), `MarkAsUsed`, `MicroflowActionInfo`, `MicroflowReturnType`, `Name`,
`ObjectCollection` (`Microflows$MicroflowObjectCollection` z `Objects: [3, …]`),
`ReturnVariableName`, `StableId` (świeży GUID), `Url`, `UrlSearchParameters` (`[1]`), `WorkflowActionInfo`.

- **Parametry** leżą w `ObjectCollection.Objects` jako `Microflows$MicroflowParameter`
  (klucze m.in. `Name`, `VariableType`, `IsRequired`, `DefaultValue`, `Size "30;30"`).
- **Typy danych**: `DataTypes$VoidType`, `BooleanType`, `IntegerType`, `DecimalType`, `StringType`,
  `DateTimeType`, `ObjectType{Entity}`, `ListType{Entity}`, `EnumerationType{Enumeration}`.
- **Flow** `Microflows$SequenceFlow`: `CaseValues: [2, {Microflows$NoCase}]` albo
  `{Microflows$EnumerationCase, Value: "true"|"false"}` dla gałęzi decyzji, `OriginPointer`,
  `DestinationPointer`, `OriginConnectionIndex`, `DestinationConnectionIndex` (int64; 0 góra, 1 prawo,
  2 dół, 3 lewo), `IsErrorHandler`, `Line: {Microflows$BezierCurve, …}`.
- **Wszystkie flowy**, także te z wnętrza pętli, leżą w `Flows` najwyższego poziomu; zagnieżdżony
  `ObjectCollection` pętli ma tylko `Objects` **[SRC]**.
- **Geometria**: `RelativeMiddlePoint` i `Size` to stringi `"x;y"`. Rozmiary: zdarzenia `20;20`,
  aktywność `120;60`, parametr `30;30`.

| Element DSL | `$Type` obiektu / akcji | Charakterystyczne klucze |
|---|---|---|
| start / koniec | `Microflows$StartEvent` / `Microflows$EndEvent` | `ReturnValue` (wyrażenie) |
| `if` | `Microflows$ExclusiveSplit` + `Microflows$ExclusiveMerge` | `SplitCondition {Microflows$ExpressionSplitCondition, Expression}` |
| `loop` | `Microflows$LoopedActivity` | `LoopSource {Microflows$IterableList, ListVariableName, VariableName}`, `ObjectCollection` |
| każda aktywność | `Microflows$ActionActivity` | `Action`, `AutoGenerateCaption`, `Caption`, `Disabled`, `BackgroundColor` |
| `retrieve … from database` | `Microflows$RetrieveAction` + `Microflows$DatabaseRetrieveSource` | `Entity`, `XpathConstraint`, `Range {Microflows$ConstantRange, SingleObject}`, `NewSortings` |
| `retrieve … by association` | `Microflows$RetrieveAction` + `Microflows$AssociationRetrieveSource` | `AssociationId`, `StartVariableName` |
| `create` | `Microflows$CreateChangeAction` | `Entity`, `VariableName`, `Items: [2, …]`, `Commit`, `RefreshInClient` |
| `change` | `Microflows$ChangeAction` | `ChangeVariableName`, `Items` z `Microflows$ChangeActionItem {Attribute, Type "Set", Value}` |
| `commit` | `Microflows$CommitAction` | `CommitVariableName`, `WithEvents`, `RefreshInClient` (tylko SRC, brak pomiaru) |
| `delete` | `Microflows$DeleteAction` | `DeleteVariableName` (`ErrorHandlingType`: SRC i FIX się różnią – sprawdzić) |
| `var` | `Microflows$CreateVariableAction` | `VariableName`, `VariableType`, `InitialValue` |
| `set` | `Microflows$ChangeVariableAction` | `ChangeVariableName`, `Value` |
| `call` | `Microflows$MicroflowCallAction` + `Microflows$MicroflowCall` | `Microflow`, `ParameterMappings: [2, {…, Argument, Parameter}]`, `ResultVariableName`, `UseReturnVariable` |
| `log` | `Microflows$LogMessageAction` | `Level`, `Node` (wyrażenie), `MessageTemplate {Microflows$StringTemplate, Text, Parameters: [2]}` |

Właściwości zależne od wersji według tabel mxcli **[SRC]**: `Url` 10.1, `StableId` 10.2,
`UrlSearchParameters` 10.9, `ReturnVariableName` 10.12, lista `CaseValues` 10.15, `Line`/`BezierCurve` 10.16,
`IsRequired`/`DefaultValue` parametru 10.17. Wszystkie ≤ 10.24, więc kształt 10.24 *powinien* być taki jak
w 11.13 – ale to wniosek, nie pomiar. ⏳

## 7. `mx.exe` (zablokowany przez AppLocker – tylko informacyjnie)

W środowisku docelowym `mx.exe` nie startuje, więc **nic w mxgen od niego nie zależy**. Kontrolę
projektu robi `mxgen/integrity.py` (sekcja 10). Poniższe zostaje wyłącznie jako notatka, gdyby `mx.exe`
kiedyś został dopuszczony; w kodzie nie ma już niczego, co by go uruchamiało.

| Ustalenie | Źródło | U nas |
|---|---|---|
| `mx.exe` leży obok `studiopro.exe`: `C:\Program Files\Mendix\<wersja>\modeler\mx.exe` | DOC | ⏳ |
| Składnia: `mx check [OPTIONS] INPUT [suppress-warnings.json]`; opcje `-w`, `-d`, `-p` (ostrzeżenia, deprecations, wydajność) | DOC | ⏳ |
| Kod wyjścia to maska bitowa: 1 błędy, 2 ostrzeżenia, 4 deprecations, 8 wydajność | DOC | ⏳ |
| Linia błędu: `[error] [CE0117] "Error(s) in expression." at Microflow 'ACT_X'` | SRC `cmd/mxcli/docker/check.go:346-368` | ⏳ |
| Podsumowanie: `The app contains: N errors.`; przy błędzie wczytania projektu tej linii nie ma, a kod wyjścia to 1 | SRC | ⏳ |
| **`mx check` dopisuje do projektu `theme-cache/` i `deployment/sass/`** – uruchamiać tylko na kopii | SRC `check_copy.go:19-25` | ⏳ (robimy tak zawsze) |
| **`mx check` jest łagodniejszy niż Studio Pro**: toleruje brakujące i nadmiarowe właściwości. Czysty wynik nie dowodzi, że Studio Pro otworzy projekt | SRC | ręczne otwarcie w etapach 2–4 zostaje obowiązkowe |
| `mx dump-mpr [--module-names M] app.mpr` wypisuje model jako JSON | DOC | ⏳ |
| `mx update-widgets` konwertuje projekt v2 do v1 – nie używać | SRC | – |
| Czy `mx.exe` startuje pod AppLockerem | użytkownik, 2026-12-02 | ❌ nie startuje |

## 8. Blokada Studio Pro

| Ustalenie | Źródło | U nas |
|---|---|---|
| Otwarty projekt = plik `<projekt>.mpr.lock` obok `.mpr`; znika przy zamknięciu | SRC `modelsdk/mpr/studiopro_lock.go:24-30` | ⏳ eksperyment B |
| Po awarii Studio Pro plik może zostać (fałszywa blokada) | SRC | – |
| Studio Pro nie przeładowuje modelu z dysku: jego następny zapis po cichu nadpisze zmiany z zewnątrz | SRC | powód zasady „Studio Pro zamknięte” |

`mxgen.projcopy.sidecars()` traktuje jako „projekt w użyciu”: `*.mpr.lock` (bez rozróżniania wielkości
liter) oraz pliki SQLite `-wal`, `-shm`, `-journal`.

## 9. Założenia z PLAN.md: tabela zbiorcza

| Założenie z planu | Stan |
|---|---|
| Plik jednostki leży w `mprcontents/xx/yy/<guid>.mxunit` | zgodne ze źródłami (sekcja 2); u Ciebie sprawdza `doctor` |
| Tabela `Unit` ma hash zawartości do przeliczenia | zgodne: `base64(sha256(plik))` (sekcja 4); u Ciebie sprawdza `doctor` |
| Tablice BSON zaczynają się liczbą-znacznikiem | zgodne: znacznik typu listy 1/2/3 (sekcja 5); u Ciebie sprawdza `learn` |
| GUID-y to binarne pola BSON o określonym subtype | zgodne: subtype 0, układ .NET (sekcja 3); u Ciebie sprawdza `doctor` |
| `mx.exe check` działa pod AppLockerem i zwraca kody CE | ❌ `mx.exe` zablokowany; zastąpiony kontrolą w Pythonie (sekcja 10) |
| Studio Pro zostawia plik blokady | zgodne: `.mpr.lock` (sekcja 8); ⏳ do sprawdzenia u Ciebie |
| Studio Pro wykryje nową jednostkę po ponownym otwarciu | mxcli tak właśnie działa (plus `_Transaction`); dowodem będzie `clone` otwarty w Studio Pro |

Dodatkowe rzeczy, których plan nie przewidywał, a które wyszły w rozpoznaniu:

1. Tabela `_Transaction` – trzeba ją aktualizować przy zapisie (etap 7).
2. `mx check` jest niedostępny (AppLocker), a i tak był łagodniejszy niż Studio Pro – ostatecznym sędzią jest Studio Pro.
3. Liczby całkowite to int64, znaczniki tablic int32 – ważne dla round-tripu (etap 2) i buildera (etap 4).
4. `mx dump-mpr` daje oficjalny zrzut JSON – dodatkowe źródło prawdy do porównań (etap 1).

## 10. Kontrola spójności w Pythonie (`mxgen/integrity.py`)

Zamiennik `mx check` w zakresie, w jakim da się go zastąpić z samych plików. Sprawdza dokładnie te
błędy, które może wprowadzić nasz zapis. Nie zna reguł modelu Mendixa (błędy CE…).

| Kod | Co sprawdza | Hipoteza z sekcji |
|---|---|---|
| `MXG001` | plik `.mpr` da się otworzyć i ma tabelę `Unit` | 1 |
| `MXG002` | `UnitID` to 16-bajtowy blob | 1 |
| `MXG003` | każda jednostka ma plik w `mprcontents/xx/yy/` | 2 |
| `MXG004` | `ContentsHash == base64(sha256(plik))` | 4 |
| `MXG005` | plik jest poprawnym dokumentem BSON | 5 |
| `MXG006` | `$ID` dokumentu == `UnitID` | 3 |
| `MXG007` | żaden `$ID` nie powtarza się w całym projekcie | 3 |
| `MXG008` | `ContainerID` wskazuje istniejącą jednostkę | 1 |
| `MXG009` | nie ma plików `.mxunit` bez wiersza w `Unit` | 2 |
| `MXG010` | `mprcontents/mprname` == nazwa pliku `.mpr` | 2 |
| `MXG011` | `OriginPointer` / `DestinationPointer` trafiają w `$ID` z tej samej jednostki | 6 |
| `MXG012` | każda tablica zaczyna się znacznikiem int32 | 5 |

Pomiar naszym kodem na prawdziwych projektach z repo mxcli (Mendix 11.x): `PedApp` (369 jednostek) i
`TestApp` (22) – **0 problemów**; `minimal` – 67× `MXG004` (w tym projekcie hashe stron faktycznie są
nieaktualne). Na projekcie 10.24: ⏳, pokaże to `python -m mxgen doctor`.

Zasada użycia: kontrola przed zmianą daje stan bazowy, kontrola po zmianie nie może dodać żadnej nowej
linii (`mxgen.checker.new_issue_lines`). Reguła dająca fałszywy alarm na danym projekcie niczego więc nie blokuje.

Kontrola kształtu (`mxgen.build.shape_problems`): każdy wygenerowany obiekt ma dokładnie te same klucze
i typy wartości co nauczony wzorzec tego samego `$Type`. Uruchamiana przy każdym `build`.

## 11. Co narzędzie sprawdza samo na projekcie użytkownika

| Hipoteza | Gdzie sprawdzana | Skutek, gdy nie trzyma |
|---|---|---|
| tabele `Unit`, `_MetaData`, `_Transaction`; kolumny `Unit` dokładnie jak w sekcji 1 | `mprio.Project` | odmowa odczytu (`FormatError`) |
| ścieżka pliku jednostki, `ContentsHash = base64(sha256)` | `apply.model_row` na istniejącym microflowie, `doctor` | odmowa zapisu |
| `$ID` dokumentu == `UnitID`, BSON odtwarzalny bajt w bajt | `apply.model_row`; `doctor` dla wszystkich jednostek | odmowa zapisu |
| wartości `TreeConflict`, `ContentsConflicts`, `ContainmentName` nowego wiersza | kopiowane z wiersza istniejącego microflowa | – (nie są zgadywane) |
| kształt microflowa i jego elementów | `learn` + samokontrola „odtworzony 1:1” | polecenie niedostępne albo ostrzeżenie |
| wersja Mendixa szablonów == wersja projektu | `validate` | odmowa |
| projekt nie jest otwarty | plik blokady, pliki robocze SQLite, proces Studio Pro | odmowa zapisu |

Czego nie da się sprawdzić z plików: czy Studio Pro 10.24 otworzy projekt z dopisaną jednostką bez
zastrzeżeń. Dowodem jest dopiero otwarcie kopii po `clone` albo `build`.
