# DUON Gaz 0.5.3

## Poprawka granicy historii Recorder

Nowy odczyt fizyczny mógł zostać dopuszczony do rekonstrukcji do godziny przed rzeczywistym końcem wspólnych statystyk CO/CWU. Budowa historii odrzucała wtedy kotwicę, ponieważ przedziały zużycia powstają między kolejnymi punktami `sum`.

Od tej wersji:

- granica dostępnej historii odpowiada ostatniemu wspólnemu punktowi `sum` (bez dodatkowej godziny),
- nowsza kotwica pozostaje bezpiecznie zapisana i oczekuje na pokrycie przez Recorder,
- istniejąca historia oraz prowizoryczny ogon nadal mogą być aktualizowane,
- po pojawieniu się pokrycia nowa kotwica zostaje uwzględniona w rozliczonej historii; istniejący mechanizm pełnej publikacji reaguje na zmianę jej końca.

Dodano testy regresyjne odczytu na granicy pokrycia, oczekującej kotwicy oraz jej późniejszego uwzględnienia.

Bez migracji magazynu danych. Bez zmian kalibracji, taryf, SMS, Outlook i surowych statystyk źródłowych. Nie jest wymagane ponowne wpisanie odczytu.

Zaobserwowane pominięcie automatycznej publikacji na instalacji jest zgodne z tą niespójnością, jednak brak zachowanego komunikatu błędu nie pozwala potwierdzić jego przyczyny.
