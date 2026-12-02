# Plan: generator microflowów Mendix w Pythonie

Dec 2, 2026 · @Matthew

> **Zmiany 2026-12-02 względem pierwotnego planu**
>
> 1. `mx.exe` jest zablokowany przez AppLocker, tak samo jak inne obce `.exe`. Kontrolę projektu robi
>    Python (`mxgen/integrity.py`), a ostatecznym sędzią jest Studio Pro po otwarciu projektu.
> 2. **Z komputera z Mendixem nie wolno niczego wysyłać, także na prywatny GitHub.** Odpada więc model
>    „kopia projektu testowego w `fixtures/` wraca do repo, a Claude Code na niej pracuje”. Narzędzie jest
>    dostarczone w całości i działa lokalnie: strukturę plików poznaje samo, z wzorcowych microflowów
>    w Twoim projekcie testowym (`python -m mxgen learn`), i samo sprawdza, czy dobrze ją zrozumiało.
> 3. Skutek uboczny: kod nie został uruchomiony na Studio Pro 10.24 przed oddaniem. Każde kryterium
>    etapu, które wymaga Studio Pro, jest poniżej oznaczone „do sprawdzenia u Ciebie”.

## Cel i założenia

Narzędzie w czystym Pythonie: wklejasz tekstowy opis jednego microflowa, a ono dodaje go do projektu Mendix 10.24. Jeśli cokolwiek pójdzie źle, oryginalny projekt zostaje nietknięty.

### Ograniczenia środowiska

- AppLocker blokuje obce `.exe`, więc bez mxcli **i bez `mx.exe`**. Działa tylko Python z Miniforge oraz samo Studio Pro.
- Projekt w formacie MPR v2: plik `.mpr` (SQLite z rejestrem jednostek) + folder `mprcontents/` z plikami `.mxunit` (BSON).
- Zależności tylko z conda-forge: `pymongo` (moduł `bson`) i `pytest` do testów. Parser skryptu jest napisany ręcznie, więc `lark` nie jest potrzebny.
- Studio Pro musi być zamknięte podczas zapisu do oryginału.
- Repo wolno tylko pobierać. Dane projektu, szablony i wyniki nie opuszczają komputera z Mendixem (katalog `local/`, poza Gitem).

### Zakres pierwszej wersji

- Tylko tworzenie nowego microflowa (bez edycji istniejących).
- Aktywności: parametry, retrieve (z bazy i po asocjacji), create / change / commit / delete object, create / change variable, call microflow, log message, decyzja (if/else na wyrażeniu), pętla, return.
- Rules później, jako rozszerzenie tego samego mechanizmu.

**Gwarancja „wszystko albo nic”:** każda zmiana powstaje najpierw na kopii projektu i przechodzi kontrolę spójności w Pythonie. Do oryginału trafia dopiero po sukcesie, z kopią zapasową, a `undo` cofa ją jednym poleceniem.

**Granica tej gwarancji:** Python sprawdza spójność plików (rejestr jednostek, hashe, identyfikatory, wskaźniki, kształt BSON) i poprawność skryptu względem modelu (walidacja z etapu 5). Nie zna reguł modelu Mendixa (błędy CE…). Te pokazuje dopiero Studio Pro po otwarciu projektu. Dlatego domyślny tryb pracy jest dwuetapowy: najpierw kopia, którą można obejrzeć w Studio Pro, potem zapis do oryginału.

## Jak narzędzie radzi sobie bez danych z Twojego projektu w repo

Pierwotny plan zakładał, że każde pole struktury BSON pochodzi z prawdziwego microflowa zapisanego przez Studio Pro 10.24. Ta zasada zostaje, zmienia się tylko miejsce, w którym jest spełniana: zamiast w repo, na Twoim komputerze.

- **Wzorce.** W projekcie testowym klikasz 19 małych microflowów `REF_...` o ściśle opisanej treści ([`wzorce.md`](wzorce.md)).
- **Nauka.** `learn` wycina z nich szablony. Wie, co wpisałeś we wzorcu (np. zmienną `Suma`), więc sprawdza, że pole, które zamierza podmieniać, naprawdę trzyma tę wartość. Nazwy pól w kodzie (np. `Action.VariableName`, zmierzone na projektach Mendix 11.x) są tylko podpowiedzią: gdy pole nazywa się inaczej, narzędzie szuka go po wartości, a gdy nie da się go wskazać jednoznacznie, wzorzec nie zostaje nauczony i jego polecenia są niedostępne.
- **Kopiowanie zamiast składania.** Każdy generowany obiekt to kopia szablonu z nowymi identyfikatorami. Narzędzie zmienia tylko sprawdzone pola, zawsze na wartość tego samego typu, i nigdy nie dopisuje pola, którego wzorzec nie miał.
- **Samokontrola.** Po nauce narzędzie odtwarza każdy wzorzec ze skryptu i porównuje z oryginałem. „Odtworzony 1:1” to dowód, że dane polecenie generuje dokładnie to, co Studio Pro w Twojej wersji.
- **Bramki przed zapisem.** Przed każdym zapisem narzędzie sprawdza na istniejącym microflowie z tego samego projektu, że rozumie regułę ścieżki pliku i hash zawartości oraz że umie odtworzyć plik bajt w bajt. Jeśli nie, odmawia.

## Architektura

Pakiet `mxgen` w Pythonie. Każdy błąd przed zapisem kończy pracę, a oryginał nie jest dotykany.

```
wzorce REF_... → learn → local/templates.bson
skrypt .mxs → parser (dsl) → walidacja (validate) → builder z szablonów (build)
            → kontrola spójności oryginału (stan bazowy) → kopia projektu → zapis na kopii
            → kontrola spójności kopii (liczą się tylko nowe problemy)
            → [obejrzyj kopię w Studio Pro]
            → kopia zapasowa → zapis do oryginału (transakcja) → kontrola → gotowe albo undo
```

Błąd składni lub walidacji zatrzymuje wszystko jeszcze przed kopią; nowy problem wykryty przez kontrolę spójności zatrzymuje przed zapisem do oryginału.

| Moduł | Odpowiada za |
|---|---|
| `mxgen/mprio.py` | odczyt `.mpr` (SQLite) i `.mxunit` (BSON), GUID-y, indeks modułów, encji, atrybutów, asocjacji, dokumentów |
| `mxgen/dsl.py` | parser skryptu i drzewo (dataclasses) |
| `mxgen/validate.py` | walidacja semantyczna z numerami linii i podpowiedziami |
| `mxgen/templates.py` | uczenie szablonów z wzorców `REF_...`, plik `local/templates.bson` |
| `mxgen/reference.py` | wzorce zapisane jako skrypty |
| `mxgen/selfcheck.py` | odtworzenie wzorców i porównanie z oryginałem |
| `mxgen/build.py` | drzewo skryptu → dokument microflowa, układ na diagramie, kontrola kształtu, klonowanie |
| `mxgen/integrity.py` | kontrola spójności projektu: rejestr, hashe, `$ID`, wskaźniki, BSON |
| `mxgen/checker.py` | `PyChecker` i reguła „liczą się tylko nowe problemy” |
| `mxgen/apply.py` | bramki formatu, kopia, kontrola przed i po, kopia zapasowa, zapis, przywracanie, `undo` |
| `mxgen/projcopy.py` | kopie projektu, odciski plików, wykrywanie blokady |
| `mxgen/service.py`, `mxgen/cli.py`, `mxgen/gui.py` | operacje wspólne, wiersz poleceń, okienko Tkinter |
| `explore.py` | szczegółowy raport o formacie projektu, `snapshot` i `diff` (diagnoza) |
| `tests/` | testy pytest na syntetycznym projekcie o kształcie zmierzonym na Mendix 11.x |

## Etapy

Stan na 2026-12-02: wszystkie etapy są zaimplementowane i przechodzą testy bez Mendixa (w tym pełny cykl na kopii prawdziwego projektu Mendix 11.13 z danych testowych mxcli). „Do sprawdzenia u Ciebie” oznacza część kryterium, której bez Studio Pro 10.24 nie dało się potwierdzić.

### Etap 0. Projekt testowy i rozpoznanie formatu

- [ ] Utwórz w Studio Pro 10.24 prywatny projekt testowy w formacie MPR v2 i wzorcowe microflowy: [`wzorce.md`](wzorce.md). **To Twoja część.**
- [x] `explore.py`: schemat SQLite, przykładowe wiersze tabeli `Unit`, ścieżki plików, weryfikacja hipotez o ścieżce i hashu.
- [x] `docs/format.md`: gdzie leży plik dla `UnitID`, kolumny `Unit`, sposób liczenia hasha (z kodu mxcli i z projektów 11.x).
- [x] ~~`mx.exe check`~~ nie działa pod AppLockerem; zamiast niego kontrola spójności w Pythonie.

**Kryterium (do sprawdzenia u Ciebie):** `python -m mxgen doctor PROJEKT.mpr` nie pokazuje żadnego `[BLAD ]` na nietkniętym projekcie testowym.

### Etap 1. Odczyt modelu

- [x] `mprio`: odczyt `.mpr` z kopii tymczasowej, lista jednostek, dekodowanie `.mxunit`.
- [x] GUID-y (binarne, subtype 0, kolejność bajtów .NET) i tablice ze znacznikiem na początku.
- [x] `python -m mxgen dump PROJEKT.mpr Modul.Nazwa` zapisuje dokument jako czytelny JSON.
- [x] Indeks nazw: moduły, foldery, encje, atrybuty (z dziedziczeniem), asocjacje, dokumenty.

**Kryterium (do sprawdzenia u Ciebie):** `learn` znajduje wszystkie wzorce, a `check` rozpoznaje encje i atrybuty projektu.

### Etap 2. Round-trip bez zmian

- [x] Odczyt i ponowne zakodowanie każdej jednostki daje te same bajty: sprawdza to `doctor` (wszystkie jednostki) i bramka przed każdym zapisem. Na projektach 11.x: 369 z 369 jednostek identycznych.
- [x] Narzędzie nigdy nie przepisuje istniejących jednostek, więc test „przepisz wszystko i otwórz w Studio Pro” nie jest potrzebny.

**Kryterium (do sprawdzenia u Ciebie):** `doctor` pokazuje „kazda jednostka po odczycie i ponownym zakodowaniu jest bajt w bajt taka sama”.

### Etap 3. Klonowanie istniejącego microflowa

- [x] `python -m mxgen clone PROJEKT.mpr Modul.Zrodlo NowaNazwa`: kopia struktury, nowe GUID-y, przemapowane odwołania.
- [x] Dodanie jednostki: plik `.mxunit` we właściwym miejscu + wiersz w `Unit` + nowy `LastTransactionID`.

**Kryterium (do sprawdzenia u Ciebie):** sklonowany microflow otwiera się w Studio Pro i panel Errors nie ma nowych błędów. **To pierwszy i najważniejszy test na 10.24**: dowodzi, że Studio Pro przyjmuje jednostkę dodaną przez narzędzie.

### Etap 4. Szablony elementów

- [x] Szablony powstają lokalnie poleceniem `learn` i leżą w `local/templates.bson` (zamiast plików JSON w repo).
- [x] Każdy szablon ma sprawdzone pola do podmiany; reszta jest kopiowana bez zmian.
- [x] Builder tworzy `ObjectCollection` i `Flows` i nadaje nowe GUID-y.
- [x] Kontrola kształtu: każdy wygenerowany obiekt ma dokładnie te klucze i typy wartości co wzorzec tego samego `$Type`.

**Kryterium:** builder odtwarza każdy wzorzec 1:1 (samokontrola w `learn`). **Do sprawdzenia u Ciebie:** wynik `learn` na 10.24 i otwarcie wygenerowanego microflowa w Studio Pro.

### Etap 5. Parser DSL i walidacja

- [x] Parser pisany ręcznie (linia po linii, wcięcia), wynik: dataclasses. Odstępstwo od planu: bez `lark`, żeby mieć o jedną zależność mniej i lepsze komunikaty.
- [x] Walidacja przed dotknięciem projektu: moduł, encje, atrybuty, asocjacje, wywoływane microflowy i ich parametry, wolna nazwa, zmienne zadeklarowane przed użyciem, `return` na każdej ścieżce.
- [x] Błędy z numerem linii i podpowiedzią, np. `linia 4: encja Sales.Oder nie istnieje (czy chodzilo o Sales.Order?)`.

**Kryterium:** spełnione; kilkadziesiąt poprawnych i błędnych skryptów w `tests/test_dsl.py` i `tests/test_validate.py`.

### Etap 6. Układ na diagramie

- [x] Sekwencja w poziomie co stały krok, gałąź decyzji rząd niżej i merge, pętla jako kontener o rozmiarze zależnym od zawartości.
- [x] Rozmiary i pozycje w formacie z wzorców (`RelativeMiddlePoint`, `Size`); testy sprawdzają, że elementy się nie nakładają.

**Kryterium (do sprawdzenia u Ciebie):** wygenerowane microflowy są czytelne w Studio Pro bez ręcznego przesuwania.

### Etap 7. Transakcyjny zapis

- [x] Odmowa, gdy projekt jest otwarty (plik blokady, pliki robocze SQLite; przy `apply` i `undo` także działający proces Studio Pro).
- [x] Kontrola spójności na oryginale (stan bazowy) i na kopii po zmianie; porażką są tylko nowe problemy.
- [x] Tryb dwuetapowy: `build` zostawia kopię do obejrzenia, `apply` przenosi zmianę; `build --apply` robi oba kroki.
- [x] `apply` odmawia, gdy projekt zmienił się od czasu `build`.
- [x] Kopia zapasowa pliku `.mpr`, zapis w transakcji SQLite, przy każdym wyjątku przywrócenie stanu sprzed zapisu.
- [x] `undo` przywraca stan sprzed ostatniego zapisu; odmawia, gdy projekt był potem zmieniany.

**Kryterium:** spełnione w testach (`tests/test_apply.py`): błąd w skrypcie, nowy problem w kontroli, przerwanie w połowie zapisu zostawiają oryginał bajt w bajt bez zmian; `undo` przywraca oryginał bajt w bajt. **Do sprawdzenia u Ciebie:** czy Studio Pro 10.24 zostawia plik `<projekt>.mpr.lock` przy otwartym projekcie (hipoteza).

### Etap 8. Interfejs

- [x] CLI: `doctor`, `learn`, `status`, `check`, `build`, `apply`, `undo`, `clone`, `dump`.
- [x] Okienko Tkinter (`python -m mxgen gui`): pole tekstowe, ścieżka projektu, przyciski, log.
- [ ] Później: Rules, edycja istniejących microflowów, komenda odwrotna (microflow → skrypt), narzędzie MCP dla Local Mendix Agenta.

**Kryterium (do sprawdzenia u Ciebie):** wklejony skrypt → microflow w projekcie albo czytelna lista błędów i zero zmian.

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

Pełny opis składni i tego, co sprawdza `check`: [`skrypt.md`](skrypt.md).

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
| `folder A/B`, `continue` | dodane w trakcie: folder docelowy i Continue w pętli |

Składnię trzymaj blisko MDL z mxcli: modele językowe ją znają, a później łatwiej będzie przejść na mxcli, jeśli zostanie dopuszczone.

## Bezpieczeństwo i rzeczy do zweryfikowania

Największe ryzyko to zapis, który Studio Pro przyjmie, ale który po cichu uszkodzi projekt. Stąd zasady:

- Nigdy nie zapisuj do oryginału bez kopii zapasowej i bez czystej kontroli spójności na kopii.
- Po każdym zapisie otwórz projekt w Studio Pro i sprawdź panel Errors. Nowe błędy = `undo`.
- Nie zgaduj struktury BSON: każde pole bierz z prawdziwego microflowa zapisanego przez Studio Pro 10.24 (szablony z etapu 4, uczone lokalnie poleceniem `learn`).
- Nie modyfikuj istniejących jednostek w pierwszej wersji, tylko dodawaj nowe.
- Ćwicz wyłącznie na prywatnym projekcie testowym. Na projekt firmowy dopiero po akceptacji lidera i IT.
- Claude Code nie może widzieć kodu ani plików projektu firmowego.
- Z komputera z Mendixem nic nie jest wysyłane: ani projekt, ani szablony, ani wyniki. Katalog `local/` jest poza Gitem.

### Niepewne założenia i jak je teraz sprawdzasz u siebie

Pierwotnie miały je potwierdzić etapy 0–2 na danych w repo. Teraz sprawdza je samo narzędzie na Twoim projekcie i odmawia zapisu, gdy któreś nie trzyma.

| Założenie | Jak sprawdzić |
|---|---|
| Plik jednostki leży w `mprcontents/xx/yy/<guid>.mxunit` | `doctor`: „regula sciezki pliku i hash zawartosci zgadzaja sie” |
| Tabela `Unit` w `.mpr` ma hash zawartości, który trzeba przeliczyć | `doctor` (ta sama linia); bramka przed każdym zapisem |
| Tablice w BSON Mendixa zaczynają się liczbą-znacznikiem | `learn`: szablon bez znacznika nie zostaje nauczony; `dump` do obejrzenia |
| GUID-y to binarne pola BSON o określonym subtype | `doctor`: `$ID` dokumentu == `UnitID`; bramka przed zapisem |
| ~~`mx.exe check` działa pod AppLockerem~~ **Fałszywe:** `mx.exe` jest zablokowany | obejście: kontrola spójności w Pythonie i panel Errors w Studio Pro |
| Studio Pro zostawia plik blokady przy otwartym projekcie | otwórz projekt i uruchom `doctor`: ma zgłosić, że projekt jest otwarty. Przy `apply` i `undo` narzędzie sprawdza dodatkowo proces Studio Pro |
| Studio Pro wykryje nową jednostkę po ponownym otwarciu bez dodatkowych zmian | `clone` na projekcie testowym i otwarcie kopii w Studio Pro (pierwszy test u Ciebie) |

Jeśli któreś założenie okaże się fałszywe w sposób, którego nie da się obejść, plan wraca do wtyczki C# z Extensibility API.

## Jak prowadzić dalszą pracę

1. Kolejność pierwszego uruchomienia jest w `README.md`: testy → wzorce → `doctor` → `learn` → `clone` → `build` → `apply`.
2. Jeśli coś nie działa na 10.24, do rozmowy z Claude Code wystarczy **tekst komunikatu** narzędzia (`[BLAD ]`, `[BRAK ]`, `[UWAGA]`) albo treść błędu z panelu Errors. Komunikaty zawierają nazwy pól i wzorców z projektu testowego, nie dane firmowe. Plików projektu nie trzeba nikomu pokazywać.
3. Prawdziwy projekt testowy trzymaj w lokalnym Gicie, żeby każdą zmianę dało się cofnąć także poza `undo`.
4. Każdą nową klasę błędu, którą pokaże Studio Pro, a którą da się wykryć z plików, dopisujemy jako regułę `MXG…` w `mxgen/integrity.py` z testem.
5. Testy (pytest) piszemy razem z kodem. Dla zapisu: każdy test kończy się porównaniem oryginału bajt w bajt.
6. Kod mxcli (open source, Go) wolno czytać jako źródło wiedzy o formacie. Nie kopiujemy go, tylko sprawdzamy nim ustalenia.
