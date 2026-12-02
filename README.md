# mxgen

Generator microflowów Mendix w czystym Pythonie. Wklejasz tekstowy opis jednego microflowa,
a narzędzie dodaje go do projektu Mendix 10.24 (format MPR v2). Jeśli cokolwiek pójdzie źle,
oryginalny projekt zostaje nietknięty.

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

> **Stan: etap 0 z 8.** Generator jeszcze nie istnieje. Gotowe są narzędzia do rozpoznania formatu
> i dokumentacja hipotez; brakuje prawdziwego projektu testowego w `fixtures/`.
> Projekt nieoficjalny, niezwiązany z Mendix Technology B.V.

## Dlaczego tak

- W środowisku docelowym AppLocker blokuje obce `.exe`, więc nie da się użyć [mxcli](https://github.com/mendixlabs/mxcli).
  Działa tylko Python (Miniforge) i `mx.exe` z instalacji Studio Pro.
- Gwarancja „wszystko albo nic”: zmiana powstaje na kopii projektu, przechodzi `mx check`
  i dopiero wtedy trafia do oryginału, z kopią zapasową.
- Niczego nie zgadujemy: każdy bajt struktury pochodzi z microflowa zapisanego przez Studio Pro.

Pełny plan, etapy i kryteria: [`docs/PLAN.md`](docs/PLAN.md).

## Co jest w repo

| Ścieżka | Zawartość |
|---|---|
| [`docs/PLAN.md`](docs/PLAN.md) | plan projektu: etapy 0–8, DSL, zasady bezpieczeństwa |
| [`docs/format.md`](docs/format.md) | stan wiedzy o formacie MPR v2, z oznaczeniem źródła i tego, co jeszcze niepotwierdzone |
| [`docs/etap0.md`](docs/etap0.md) | instrukcja: projekt testowy, eksperymenty, weryfikacja |
| `explore.py` | raport o formacie projektu, `snapshot` i `diff`; tylko odczyt |
| `verify_stage0.py` | weryfikacja etapu 0 jednym poleceniem (na komputerze z Mendixem) |
| `mxgen/checker.py` | `mx check` za interfejsem `Checker`: `MxChecker` i `RecordedChecker` |
| `mxgen/projcopy.py` | kopie projektu, odciski plików, wykrywanie blokady |
| `tools/sync_fixture.py` | odświeżenie `fixtures/project/` po zmianie projektu testowego |
| `tests/` | testy pytest; działają bez Mendixa na syntetycznym projekcie |
| `fixtures/` | kopia projektu testowego i zapisane wyniki `mx.exe` (pojawią się po etapie 0) |

## Szybki start

```
conda env create -f environment.yml
conda activate mxgen
python -m pytest -m "not mendix"
```

Rozpoznanie dowolnego projektu MPR v2 (niczego nie zapisuje w projekcie):

```
python explore.py C:\sciezka\Projekt.mpr -o raport.txt
python explore.py C:\sciezka\Projekt.mpr --dump NazwaMicroflowa
python explore.py snapshot C:\sciezka\Projekt.mpr -o przed.json
python explore.py diff przed.json po.json
```

Następny krok to [`docs/etap0.md`](docs/etap0.md).

## Zasady bezpieczeństwa

- Ćwiczymy wyłącznie na prywatnym projekcie testowym. To repo jest publiczne: do `fixtures/`
  nie może trafić nic z projektu firmowego.
- Żaden skrypt nie pisze do oryginalnego projektu bez kopii zapasowej i czystego `mx check` na kopii.
  Na etapie 0 skrypty w ogóle nie zapisują niczego w projekcie.
- Studio Pro musi być zamknięte podczas zapisu.
- W pierwszej wersji tylko dodajemy nowe jednostki, nie zmieniamy istniejących.
