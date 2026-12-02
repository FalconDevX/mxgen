# Składnia skryptu `.mxs`

Jeden plik = jeden microflow. Pierwsza linia to nazwa, reszta jest wcięta (spacjami, jak w Pythonie).
Wyrażenia przechodzą do Mendixa bez zmian, więc pisze się je dokładnie tak jak w Studio Pro.
Linie zaczynające się od `#` albo `//` to komentarze. Plik zapisz w UTF-8.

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

## Nagłówek

| Linia | Znaczenie |
|---|---|
| `microflow Modul.Nazwa` | moduł musi istnieć, nazwa musi być wolna |
| `folder A/B` | opcjonalnie: istniejący folder w module; bez tej linii microflow trafia do korzenia modułu |
| `param Nazwa: Typ` | parametr; dowolna liczba |
| `returns Typ` | typ zwracany; bez tej linii microflow nic nie zwraca |

Typy: `String`, `Integer`, `Boolean`, `Decimal`, `DateTime`, `Modul.Encja`, `list of Modul.Encja`.

## Polecenia

| Polecenie | Element w Mendix |
|---|---|
| `retrieve X: list of Modul.Encja from database` | Retrieve z bazy, wszystkie obiekty |
| `retrieve X: Modul.Encja from database` | Retrieve z bazy, pierwszy obiekt |
| `... from database where '[xpath]'` | to samo z warunkiem XPath |
| `retrieve X: list of Modul.Encja by association $Obiekt/Modul.Asocjacja` | Retrieve po asocjacji (bez `list of`, gdy asocjacja prowadzi do jednego obiektu) |
| `create X: Modul.Encja` + wcięte `Atrybut = wyrażenie` | Create object (bez commita) |
| `change $X` + wcięte `Atrybut = wyrażenie` | Change object (bez commita) |
| `commit $X` / `delete $X` | Commit / Delete (obiekt albo lista) |
| `var X: Typ = wyrażenie` | Create variable (tylko typy proste) |
| `set X = wyrażenie` | Change variable |
| `call Modul.Microflow(Parametr = wyrażenie, ...) -> X` | Call microflow; `-> X` pomiń, gdy wynik niepotrzebny |
| `log info\|warning\|error Węzeł 'tekst'` | Log message |
| `if wyrażenie` / `else` | decyzja; gałęzie łączy merge |
| `loop X in $Lista` | pętla po liście |
| `continue` | Continue w pętli |
| `return wyrażenie` / `return` | koniec microflowa |

### Przypisania w `create` i `change`

- `Atrybut = wyrażenie` – atrybut encji; narzędzie dopisuje moduł i encję.
- `Asocjacja = $Obiekt` – asocjacja z tego samego modułu co encja.
- `Modul.Asocjacja = $Obiekt` – asocjacja z innego modułu.
- `Modul.Encja.Atrybut = wyrażenie` – pełna nazwa atrybutu; potrzebna, gdy narzędzie nie zna typu
  zmiennej (np. wynik `call`, którego typu nie umiało odczytać).

### Bloki

`if`, `else`, `loop`, `create` i `change` mają wcięty blok. `else` stoi samo w linii, na poziomie
swojego `if`. Zamiast `else if` napisz `else`, a w nim wcięte `if`.

## Co sprawdza `check`

Przed dotknięciem projektu narzędzie sprawdza, że:

- każde użyte polecenie ma nauczony wzorzec (`python -m mxgen status`),
- moduł, folder, encje, atrybuty, asocjacje i wywoływane microflowy istnieją; przy literówce podpowiada
  najbliższą nazwę, np. `linia 4: encja Sales.Oder nie istnieje (czy chodzilo o Sales.Order?)`,
- nazwa microflowa jest wolna,
- `call` podaje dokładnie te parametry, które ma wywoływany microflow,
- każda zmienna `$X` użyta w wyrażeniu jest wcześniej zadeklarowana i nie jest deklarowana dwa razy
  (zmienna z gałęzi `if` albo z pętli nie jest widoczna za nią, tak jak w Mendixie),
- gdy jest `returns`, każda ścieżka kończy się `return wyrażenie`; nie ma kodu za `return`,
- `return` nie stoi w pętli, `continue` stoi tylko w pętli,
- cudzysłowy i nawiasy w wyrażeniach są domknięte.

Encji z modułu `System` (np. `System.User`) i atrybutów odziedziczonych po nich narzędzie nie umie
sprawdzić – projekt ich nie zawiera. Wtedy ostrzega (`[UWAGA]`) i przepuszcza.

## Czego nie sprawdza

Treści wyrażeń. Literówka w `$Zamowienie/Sumaa` wewnątrz wyrażenia, zły typ albo nieznana funkcja wyjdą
dopiero w panelu Errors Studio Pro. Dlatego `build` robi najpierw kopię do obejrzenia.

## Ograniczenia tej wersji

- Tylko nowe microflowy; istniejących narzędzie nie zmienia.
- Bez obsługi błędów (error handlers), `break`, pętli `while`, parametrów w tekście logu, sortowania
  i zakresów w retrieve, Rules, nanoflowów, akcji Java i stron.
- `create` i `change` nie commitują; użyj osobnego `commit`.
- Uprawnienia (Allowed roles) nowego microflowa są puste – ustaw je w Studio Pro.

## Układ na diagramie

Kroki idą w poziomie co stały odstęp. Przy `if` z `else` gałąź true biegnie dalej w prawo, a false
rząd niżej; przy `if` bez `else` treść leży rząd niżej, a linia false biegnie prosto. Pętla jest
kontenerem, którego rozmiar wynika z zawartości.
