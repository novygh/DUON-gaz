# DUON Gaz 0.5.7 — odporność synchronizacji Outlook

Po przejściowym błędzie transportu, odpowiedzi usługi tokenowej lub Microsoft Graph HTTP 408/429/5xx integracja ponawia po 1, 5, 15, 60 i 180 minutach. Łącznie 4 h 21 min od pierwszego błędu (bez czasu żądań i dłuższego Retry-After). Podczas ponawiania sensor pokazuje stan Ponawianie, lecz nie generuje alertu Outlook; inne usterki nadal są raportowane niezależnie. Po pięciu nieudanych ponowieniach istniejące powiadomienie HA zgłasza problem, a próby co trzy godziny trwają aż do odzyskania połączenia. Poprawna synchronizacja automatycznie usuwa stan ponawiania i powiadomienie, o ile nie ma innych problemów.

Stan ponawiania jest zapisywany w magazynie HA. Reload/restart odtwarza termin, wcześniejsza ręczna nieudana próba nie zużywa budżetu; ręczny sukces anuluje oczekującą próbę. Harmonogram dzienny pozostaje aktywny. Nie dodano ciągłego pollingu. Wymagana ponowna autoryzacja, błędy konfiguracji i blokady importu nadal są zgłaszane od razu. Błędy przejściowe przy pobieraniu załączników nie blokują paczki jako błędny PDF.

Diagnostyka: `outlook_ponawianie` (liczba nieudanych prób, pierwszy błąd, następna próba, stan) i `outlook_bledy_techniczne` (lokalny kod, etap, status HTTP). Nie zapisujemy surowych treści odpowiedzi OAuth/Graph ani tokenów w nowych polach diagnostycznych. Do czasu potwierdzenia synchronizacji koszt może być nieaktualny.

Nie zmieniono parsera, kalibracji, taryf, identyfikatorów encji i statystyk, historii lub SQL. Aktualizacja bez usuwania danych. Wymagane potwierdzenie CI i rzeczywistej pracy na HA przed publikacją.
