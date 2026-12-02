# Plan: generator microflowów Mendix w Pythonie

Dec 2, 2026 · @Matthew

> **Zmiana 2026-12-02:** `mx.exe` jest w środowisku docelowym zablokowany przez AppLocker, tak samo jak
> inne obce `.exe`. Plan nie opiera się już na `mx check`. Kontrolę projektu robi Python
> (`mxgen/integrity.py`, `PyChecker`), a ostatecznym sędzią jest Studio Pro po otwarciu projektu.
> `MxChecker` zostaje jako opcjonalny dodatek tam, gdzie `mx.exe` da się uruchomić.

## Cel i założenia

Narzędzie w czystym Pythonie: wklejasz tekstowy opis jednego microflowa, a ono dodaje go do projektu Mendix 10.24. Jeśli cokolwiek pójdzie źle, oryginalny projekt zostaje nietknięty.

### Ograniczenia środowiska

- AppLocker blokuje obce `.exe`, więc bez mxcli **i bez `mx.exe`**. Działa tylko Python z Miniforge oraz samo Studio Pro.
- Projekt w formacie MPR v2: plik `.mpr` (SQLite z rejestrem jednostek) + folder `mprcontents/` z plikami `.mxunit` (BSON).
- Zależności tylko z conda-forge: `pymongo` (moduł `bson`), `lark` (parser), `pytest`.
- Studio Pro musi być zamknięte podczas zapisu do oryginału.

### Zakres pierwszej wersji

- Tylko tworzenie nowego microflowa (bez edycji istniejących).
- Aktywności: parametry, retrieve (z bazy i po asocjacji), create / change / commit / delete object, create / change variable, call microflow, log message, decyzja (if/else na wyrażeniu), pętla, return.
- Rules później, jako rozszerzenie tego samego mechanizmu.

**Gwarancja „wszystko albo nic”:** każda zmiana powstaje najpierw na kopii projektu i przechodzi kontrolę spójności w Pythonie. Do oryginału trafia dopiero po sukcesie, z kopią zapasową, a `undo` cofa ją jednym poleceniem.

**Granica tej gwarancji:** Python sprawdza spójność plików (rejestr jednostek, hashe, identyfikatory, wskaźniki, kształt BSON) i poprawność skryptu względem modelu (walidacja z etapu 5). Nie zna reguł modelu Mendixa (błędy CE…). Te pokazuje dopiero Studio Pro po otwarciu projektu. Dlatego domyślny tryb pracy jest dwuetapowy: najpierw kopia, którą można obejrzeć w Studio Pro, potem zapis do oryginału.

## Podział pracy: Claude Code bez Mendixa

Claude Code nie ma Studio Pro, więc pracuje wyłącznie na plikach skopiowanych z projektu testowego. Ty jesteś łącznikiem: uruchamiasz rzeczy na komputerze z Mendixem i przynosisz wyniki do repo.

### Zasady, które to umożliwiają

- `fixtures/` w repo: kopia `.mpr` i `mprcontents/` z prywatnego projektu testowego. Wszystkie testy jednostkowe działają na niej, bez Mendixa.
- Kontrola projektu schowana za interfejsem `Checker`. Implementacje: `PyChecker` (kontrola spójności w czystym Pythonie; działa wszędzie i jest podstawowa), `RecordedChecker` (odtwarza zapisane wyniki, do testów) i `MxChecker` (prawdziwy `mx.exe`; opcjonalny, bo AppLocker go blokuje).
- Testy wymagające Mendixa oznaczone `@pytest.mark.mendix`. Claude Code uruchamia `pytest -m "not mendix"`, ty pełne `pytest`.
- Każdy etap kończy się skryptem weryfikacyjnym `verify_stageN.py`, który uruchamiasz u siebie. Wynik (log, zrzut ekranu) wraca do `fixtures/` albo do rozmowy z Claude Code.

| Etap | Claude Code (bez Mendixa) | Ty (komputer z Mendixem) | Co wraca do repo |
|---|---|---|---|
| 0 | pisze `explore.py` i instrukcję | tworzysz projekt testowy i wzorcowe microflowy, uruchamiasz `verify_stage0.py` | kopia projektu w `fixtures/`, wynik `explore.py`, wynik kontroli spójności |
| 1 | odczyt, dump, indeks nazw, testy na `fixtures/` | nic | nic |
| 2 | round-trip i test bajtowy | otwierasz przepisaną kopię w Studio Pro, sprawdzasz panel Errors | wynik `verify_stage2.py`, zrzut panelu Errors |
| 3 | klonowanie i dodawanie jednostki | otwierasz wynik w Studio Pro, sprawdzasz panel Errors | wynik `verify_stage3.py`, zrzut ekranu |
| 4 | szablony wycięte z `fixtures/`, builder | sprawdzasz wygenerowane microflowy w Studio Pro | zrzuty ekranu, błędy z panelu Errors |
| 5 | parser i walidacja, w całości offline | nic | nic |
| 6 | layout | oceniasz wygląd diagramów | zrzuty ekranu |
| 7 | logika zapisu, testy awarii z `PyChecker` i `RecordedChecker` | testy awarii na projekcie testowym, otwarcie w Studio Pro | logi |
| 8 | CLI i okienko | test końcowy | uwagi |

Kiedy dodajesz nowy wzorcowy microflow w Studio Pro, kopiujesz ponownie cały projekt testowy do `fixtures/` i commitujesz. Claude Code zawsze pracuje na aktualnej kopii.

## Architektura

Pakiet `mxgen` w Pythonie. Każdy błąd przed zapisem kończy pracę, a oryginał nie jest dotykany.

```
skrypt .mxs → parser (dsl) → walidacja (validate + index) → builder + layout
            → kontrola spójności oryginału (stan bazowy) → kopia projektu → zapis na kopii
            → kontrola spójności kopii (liczą się tylko nowe problemy)
            → [opcjonalnie: obejrzyj kopię w Studio Pro]
            → kopia zapasowa → zapis do oryginału (transakcja) → kontrola → gotowe albo undo
```

Błąd składni lub walidacji zatrzymuje wszystko jeszcze przed kopią; nowy problem wykryty przez kontrolę spójności zatrzymuje przed zapisem do oryginału.

| Moduł | Odpowiada za |
|---|---|
| `mxgen/mprio.py` | odczyt `.mpr` (SQLite) i `.mxunit` (BSON), zapis nowej jednostki |
| `mxgen/ids.py` | generowanie i kodowanie GUID-ów |
| `mxgen/index.py` | indeks modułów, encji, atrybutów, asocjacji, microflowów |
| `mxgen/dsl/` | gramatyka lark, parser, AST |
| `mxgen/validate.py` | walidacja semantyczna z numerami linii |
| `mxgen/templates/` | szablony elementów wycięte z wzorcowych microflowów |
| `mxgen/builder.py` | AST → struktura BSON microflowa |
| `mxgen/layout.py` | pozycje elementów na diagramie |
| `mxgen/integrity.py` | kontrola spójności projektu w Pythonie: rejestr, hashe, `$ID`, wskaźniki, BSON |
| `mxgen/checker.py` | interfejs `Checker`: `PyChecker`, `RecordedChecker` i opcjonalny `MxChecker` |
| `mxgen/apply.py` | kopia, kontrola przed i po, kopia zapasowa, zapis, rollback, undo |
| `mxgen/cli.py`, `mxgen/gui.py` | komendy `dump`, `check`, `build`, `apply`, `undo` i okienko Tkinter |
| `tests/`, `fixtures/` | testy pytest i kopia projektu testowego |

## Etapy

Każdy etap kończy się czymś działającym i testem. Nie zaczynaj kolejnego, dopóki poprzedni nie przechodzi kryterium.

### Etap 0. Projekt testowy i rozpoznanie formatu

- [ ] Utwórz w Studio Pro 10.24 prywatny projekt testowy w formacie MPR v2 (folder `mprcontents/` musi istnieć). Wrzuć go do Gita.
- [ ] Dodaj encje testowe (np. `Order`, `OrderLine` z asocjacją) i wzorcowe microflowy, każdy z jednym typem elementu: pusty, z parametrem, retrieve z bazy, retrieve po asocjacji, create, change, commit, delete, zmienna, call microflow, log, decyzja, pętla, return wartości.
- [x] Skrypt `explore.py`: wypisuje schemat SQLite z `.mpr` (tabele, kolumny, przykładowe wiersze tabeli `Unit`) i ścieżki plików w `mprcontents/`.
- [ ] Ustal i zapisz w `docs/format.md`: jak nazywa się i gdzie leży plik dla danego `UnitID`, jakie kolumny ma `Unit` (np. `ContainerID`, `ContainmentName`, hash zawartości) i jak liczony jest hash.
- [x] ~~Sprawdź, czy `mx.exe check projekt.mpr` działa pod AppLockerem.~~ Nie działa: `mx.exe` jest zablokowany. Zamiast niego kontrola spójności w Pythonie (`mxgen/integrity.py`). `verify_stage0.py` mimo to próbuje `mx.exe` i zapisuje wynik próby.

**Kryterium:** `docs/format.md` opisuje rejestr jednostek i ścieżki plików; kontrola spójności w Pythonie daje 0 problemów na nietkniętym projekcie testowym.

### Etap 1. Odczyt modelu

- [ ] Moduł `mprio`: otwiera `.mpr` tylko do odczytu, listuje jednostki, wczytuje `.mxunit` jako słownik (`bson.decode`).
- [ ] Ustal reprezentację GUID-ów (`$ID`, typ binarny BSON, subtype) i tablic (Mendix zapisuje na początku tablicy liczbę-znacznik, sprawdź).
- [ ] Komenda dump: `python -m mxgen dump projekt.mpr --name ACT_Test` zapisuje microflow jako czytelny JSON.
- [ ] Indeks nazw: moduły, encje, atrybuty, asocjacje, microflowy z kwalifikowanymi nazwami (`Modul.Nazwa`).

**Kryterium:** dump działa dla wszystkich wzorcowych microflowów, indeks znajduje każdą encję i atrybut.

### Etap 2. Round-trip bez zmian

- [ ] Odczytaj `.mxunit`, zakoduj z powrotem (`bson.encode`) i porównaj bajty. Muszą być identyczne. Jeśli nie są, ustal przyczynę (kolejność kluczy, typy liczb, subtype GUID) i napraw serializację.
- [ ] Test: przepisz wszystkie jednostki na kopii projektu, otwórz w Studio Pro: panel Errors bez nowych błędów, kontrola spójności czysta.

**Kryterium:** zapis bajt w bajt identyczny dla każdej jednostki. To fundament: bez tego nie przechodź dalej.

### Etap 3. Klonowanie istniejącego microflowa

- [ ] Funkcja `clone_microflow(src, new_name)`: kopia struktury, nowe GUID-y dla wszystkich elementów, przemapowanie odwołań między nimi (flowy wskazują na nowe ID).
- [ ] Dodanie nowej jednostki: plik `.mxunit` we właściwym miejscu + wiersz w tabeli `Unit` (kontener = moduł lub folder).

**Kryterium:** sklonowany microflow otwiera się w Studio Pro, działa identycznie, panel Errors bez nowych błędów, kontrola spójności czysta. To dowodzi, że umiesz dodać nową jednostkę.

### Etap 4. Szablony elementów

- [ ] Z wzorcowych microflowów wytnij po jednym elemencie każdego typu i zapisz jako szablon JSON w `templates/` (np. `retrieve_db.json`, `decision.json`).
- [ ] Każdy szablon ma opisane pola do podmiany (nazwa zmiennej, encja, wyrażenie, pozycja) i pola stałe, które kopiujesz bez zmian.
- [ ] Builder: z listy elementów tworzy `ObjectCollection` i `Flows`, nadaje nowe GUID-y.
- [ ] Kontrola kształtu w `PyChecker`: każdy wygenerowany obiekt ma dokładnie te klucze i typy wartości co wzorzec tego samego `$Type` z `fixtures/`. To zastępuje tę część `mx check`, która łapała błędy struktury.

**Kryterium:** builder z ręcznie zapisanej listy elementów (bez DSL) tworzy microflow równoważny wzorcowemu (porównanie struktury w Pythonie), a Studio Pro otwiera go bez błędów.

### Etap 5. Parser DSL i walidacja

- [ ] Gramatyka w lark dla formatu z sekcji „Format wejściowy”. Wynik: AST (dataclasses).
- [ ] Walidacja semantyczna przed dotknięciem projektu: istnieją moduł, encje, atrybuty, asocjacje i wywoływane microflowy; nazwa microflowa jest wolna; zmienne są zadeklarowane przed użyciem; każda ścieżka kończy się `return`, jeśli microflow coś zwraca.
- [ ] Błędy z numerem linii i podpowiedzią, np. `linia 4: encja Sales.Oder nie istnieje (czy chodziło o Sales.Order?)`.

**Kryterium:** testy na kilkunastu poprawnych i błędnych skryptach; błędne zatrzymują się na walidacji.

### Etap 6. Układ na diagramie

- [ ] Prosty layout: sekwencja w poziomie co stały krok, decyzja rozdziela gałęzie w pionie i łączy je merge, pętla jako kontener z wnętrzem rozłożonym tak samo.
- [ ] Rozmiary i pozycje w formacie z wzorców (np. `RelativeMiddlePoint`, `Size`).

**Kryterium:** wygenerowane microflowy są czytelne w Studio Pro bez ręcznego przesuwania.

### Etap 7. Transakcyjny zapis

- [ ] Odmowa, gdy Studio Pro ma projekt otwarty (proces `studiopro.exe` i/lub plik blokady, ustal w etapie 0).
- [ ] Kontrola spójności (`PyChecker`) na oryginale przed zmianą (lista problemów bazowych), potem na kopii po zmianie. Porażką są tylko nowe problemy.
- [ ] Tryb dwuetapowy: `build` zostawia gotową kopię do obejrzenia w Studio Pro, `apply` przenosi zmianę do oryginału. `build --apply` robi oba kroki naraz.
- [ ] `undo`: przywraca stan sprzed ostatniego zapisu z kopii zapasowej, na wypadek błędów, które pokaże dopiero Studio Pro.
- [ ] Zapis do oryginału: kopia zapasowa (zip `.mpr` + nowe pliki albo czysty stan w Gicie), potem ta sama lista operacji co na kopii (nowy plik + wiersz w `Unit` + nowy `LastTransactionID` w `_Transaction`) w transakcji SQLite.
- [ ] Każdy wyjątek = rollback i przywrócenie kopii zapasowej.

**Kryterium:** testy awarii (błąd w skrypcie, nowy problem w kontroli spójności, przerwanie w połowie zapisu) zostawiają oryginał bajt w bajt bez zmian; `undo` po udanym zapisie przywraca oryginał bajt w bajt.

### Etap 8. Interfejs

- [ ] CLI: `python -m mxgen build projekt.mpr skrypt.mxs` oraz `--dry-run` (tylko walidacja i kopia); do tego `check`, `apply` i `undo`.
- [ ] Okienko Tkinter: pole tekstowe, ścieżka projektu, przyciski „Sprawdź” i „Buduj”, log błędów.
- [ ] Opcjonalnie później: Rules, edycja istniejących microflowów, komenda odwrotna (microflow → skrypt), narzędzie MCP dla Local Mendix Agenta.

**Kryterium:** wklejony skrypt → jedno kliknięcie → microflow w projekcie albo czytelna lista błędów i zero zmian.

## Format wejściowy (DSL)

Jeden plik `.mxs` = jeden microflow. Bloki wyznaczają wcięcia (jak w Pythonie), a wyrażenia w `$...` i `'...'` przechodzą bez zmian do Mendixa, więc składnia wyrażeń jest dokładnie ta ze Studio Pro.

```
microflow Sales.ACT_PrzeliczZamowienie
  param Zamowienie: Sales.Order
  returns Decimal

  retrieve Linie: list of Sales.OrderLine by association $Zamowienie/Sales.OrderLine_Order
  if $Linie = empty
    log warning Sales 'Brak linii dla zamówienia'
    return 0
  var Suma: Decimal = 0
  loop Linia in $Linie
    set Suma = $Suma + $Linia/Kwota
  change $Zamowienie
    Suma = $Suma
  commit $Zamowienie
  return $Suma
```

### Polecenia w pierwszej wersji

| Polecenie | Element w Mendix |
|---|---|
| `param Nazwa: Typ` | parametr |
| `returns Typ` | typ zwracany |
| `retrieve X: [list of] Encja from database [where '[xpath]']` | Retrieve z bazy |
| `retrieve X: list of Encja by association $Obj/Asocjacja` | Retrieve po asocjacji |
| `create X: Encja` + wcięte `Atrybut = wyrażenie` | Create object |
| `change $X` + wcięte przypisania | Change object |
| `commit $X` / `delete $X` | Commit / Delete |
| `var X: Typ = wyrażenie` / `set X = wyrażenie` | Create / Change variable |
| `call Modul.Microflow(arg = wyrażenie) -> X` | Call microflow |
| `log info\|warning\|error Węzeł 'tekst'` | Log message |
| `if wyrażenie` / `else` | Decyzja + merge |
| `loop X in $Lista` | Pętla |
| `return wyrażenie` | End event z wartością |

Składnię trzymaj blisko MDL z mxcli: modele językowe ją znają, a później łatwiej będzie przejść na mxcli, jeśli zostanie dopuszczone.

## Bezpieczeństwo i rzeczy do zweryfikowania

Największe ryzyko to zapis, który Studio Pro przyjmie, ale który po cichu uszkodzi projekt. Stąd zasady:

- Nigdy nie zapisuj do oryginału bez kopii zapasowej i bez czystej kontroli spójności na kopii.
- Po każdym zapisie otwórz projekt w Studio Pro i sprawdź panel Errors. Nowe błędy = `undo`.
- Nie zgaduj struktury BSON: każde pole bierz z prawdziwego microflowa zapisanego przez Studio Pro 10.24 (szablony z etapu 4).
- Nie modyfikuj istniejących jednostek w pierwszej wersji, tylko dodawaj nowe.
- Ćwicz wyłącznie na prywatnym projekcie testowym. Na projekt firmowy dopiero po akceptacji lidera i IT.
- Claude Code nie może widzieć kodu ani plików projektu firmowego.

### Niepewne założenia, które etap 0–2 musi potwierdzić

| Założenie | Jak sprawdzić |
|---|---|
| Plik jednostki leży w `mprcontents/xx/yy/<guid>.mxunit` | porównaj `UnitID` z `.mpr` ze ścieżkami plików |
| Tabela `Unit` w `.mpr` ma hash zawartości, który trzeba przeliczyć | zmień microflow w Studio Pro, porównaj wiersz przed i po |
| Tablice w BSON Mendixa zaczynają się liczbą-znacznikiem | dump wzorcowego microflowa |
| GUID-y to binarne pola BSON o określonym subtype | dump + porównanie z `UnitID` |
| ~~`mx.exe check` działa pod AppLockerem~~ **Fałszywe:** `mx.exe` jest zablokowany | obejście: kontrola spójności w Pythonie i panel Errors w Studio Pro |
| Studio Pro zostawia plik blokady przy otwartym projekcie | porównaj zawartość folderu z otwartym i zamkniętym projektem |
| Studio Pro wykryje nową jednostkę po ponownym otwarciu bez dodatkowych zmian | etap 3 |

Jeśli któreś założenie okaże się fałszywe w sposób, którego nie da się obejść, plan wraca do wtyczki C# z Extensibility API.

## Jak prowadzić pracę w Claude Code

Najlepiej etapami, w osobnych sesjach, z tym dokumentem jako punktem odniesienia.

1. Wyeksportuj ten plan do Markdowna i zapisz w repo jako `docs/PLAN.md`. W `CLAUDE.md` dopisz: środowisko Windows + Miniforge, bez obcych `.exe`, Mendix 10.24, MPR v2, pracujemy etapami z `PLAN.md`.
2. Każdą sesję zaczynaj od: „Zrób etap N z docs/PLAN.md, kończąc na kryterium akceptacji”.
3. Claude Code pracuje tylko na `fixtures/`. Prawdziwy projekt testowy zostaje u ciebie, w Gicie, żeby każdą zmianę z weryfikacji dało się cofnąć.
4. Po etapach 0–2 przejrzyj `docs/format.md` sam. Wszystko dalej na nim stoi.
5. Testy (pytest) piszcie razem z kodem. Dla zapisu: każdy test kończy się porównaniem oryginału bajt w bajt.
6. Kod mxcli (open source, Go) możesz dać Claude Code jako źródło wiedzy o formacie, np. jak koduje GUID-y i tablice. Nie kopiuj go wprost, tylko sprawdzaj nim swoje ustalenia.
