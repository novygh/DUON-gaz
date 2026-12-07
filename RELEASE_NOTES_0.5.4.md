# DUON Gaz 0.5.4

## Odporniejszy import Outlook

- Akceptowany jest dotychczasowy temat wiadomości i warianty z dodatkowym dopiskiem po separatorze, np. „Duon e-faktura i pismo”.
- Zachowano wymaganie zgodnego nadawcy, skonfigurowanego folderu oraz załączników.
- Nadal ignorowane są niezabezpieczone PDF-y informacyjne. Nierozpoznany zaszyfrowany PDF blokuje paczkę przed częściowym zapisem.
- Ponowny import pozostaje idempotentny.

## Historia kosztów

- Każda nowa faktura uruchamia odświeżenie historii, również jeśli nie dodano fizycznej kotwicy.
- Rozliczone koszty pozostają zgodne z kwotami brutto faktur.
- Zmiana stawek bieżących w opcjach integracji powoduje przebudowę kosztów przy kolejnym odświeżeniu.
- Średnie ważone stawki faktur z kilkoma taryfami pozostają historyczne. Integracja nie próbuje automatycznie ustalać nowej taryfy z kolejności pozycji PDF.

## Aktualizacja

1. Zaktualizuj integrację przez HACS i uruchom ponownie Home Assistant.
2. Poczekaj na synchronizację Outlook po uruchomieniu. Jeżeli potrzeba, użyj akcji `duon_gaz.sync_outlook`.
3. Potwierdź import faktury obejmującej zmianę taryfy.
4. W opcjach DUON Gaz → Ustawienia wpisz aktualne stawki netto gazu, dystrybucji zmiennej, dystrybucji stałej, abonamentu oraz VAT zgodnie z własną taryfą.
5. Zweryfikuj publikację kosztów w Recorder po odświeżeniu.

Nie trzeba ponownie łączyć Outlook ani wpisywać ręcznych odczytów, o ile dotychczasowa konfiguracja jest poprawna. Nie ma migracji Store, zmian algorytmu kalibracji ani zmian surowych statystyk CO/CWU.

## Weryfikacja

Dodano testy regresyjne dopasowania tematów, zachowania kontroli nadawcy i załączników, odświeżenia kosztów bez nowej kotwicy oraz zastępowania prognozy fakturą bez zmiany poprzednich kosztów. Test rzeczywistej aktualizacji instalacji pozostaje do wykonania po publikacji.
