# DUON Gaz 0.5.5

## Automatyczna aktualizacja taryf z Outlook

- Rozpoznawanie pism DUON z datą wejścia taryfy w życie i tabelami stawek.
- Dobór grupy sprzedaży, dystrybucji i statusu akcyzy z faktury. Obsługiwany jest układ tabel z opłatą dystrybucyjną miesięczną, a nie stawką mocową.
- Porównanie stawek z rzeczywistymi pozycjami faktury obejmującej zmianę taryfy.
- Harmonogram stawek dla nierozliczonych godzin według lokalnej daty obowiązywania. Jednolita faktura może potwierdzić stawki do prognozowania od dnia po końcu okresu, bez przypisywania domniemanej daty prawnej.
- Faktury wielostawkowe bez rozstrzygającego pisma oraz sprzeczne informacje nie powodują zgadywania taryfy. Błędy są raportowane w diagnostyce synchronizacji.
- Najnowsza wiadomość fakturowa zostanie po aktualizacji odczytana jeszcze raz, nawet jeśli faktura została już zaimportowana. Deduplikacja faktur oraz zapis atomowy pozostają aktywne.

## Zapis ustawień

Pola stawek i współczynnika konwersji przyjmują dokładne wartości dziesiętne z kropką lub przecinkiem. Walidacja po stronie integracji odrzuca wartości nieprawidłowe, a zapis ustawień i przeładowanie wpisu są sprawdzane przed potwierdzeniem sukcesu.

Automatyczne taryfy są domyślnie włączone. Wartości ręczne w konfiguracji są zapasowe. Wyłączenie automatyki przywraca ręczne ceny; status aktywnej taryfy jest dostępny w diagnostyce, niezależnie od wartości zapasowych.

## Aktualizacja przez HACS

1. Zainstaluj 0.5.5 i uruchom ponownie Home Assistant.
2. Automatyczna synchronizacja Outlook odczyta nowe wiadomości oraz ostatnią istniejącą wiadomość fakturową. Nie trzeba usuwać historii, wpisywać ponownie hasła do PDF ani ręcznie zmieniać stawek, jeśli aktualna taryfa zostanie prawidłowo rozpoznana.
3. Sprawdź `tariff_sync`, `tariff_schedule` oraz `canonical_publication.cost_active_tariff` w diagnostyce magazynu. Sprawdź również zerowy błąd domknięcia kosztów fakturowych.

Nie zmieniono kalibracji, fizycznych kotwic, identyfikatorów statystyk ani źródłowych danych Recorder. Historyczne koszty pozostają zgodne z fakturami; godzinowy rozkład kosztów z już rozliczonych faktur wielostawkowych nadal ma charakter proporcjonalnej rekonstrukcji, nie udaje dokładnych stawek z każdej godziny.

## Weryfikacja

Testy obejmują rozpoznawanie pisma, dobór grupy i daty, odrzucanie niezgodnych i sprzecznych stawek, zmianę ceny w trakcie nierozliczonego okresu, zachowanie kwot faktur, odczyt istniejącej wiadomości bez powtórnego importu, oraz precyzyjną walidację ustawień. Reguły odczytu pisma sprawdzono także lokalnie na rzeczywistym dokumencie DUON; dokument i dane odbiorcy nie są publikowane w repozytorium. Test formularza oraz całej aktualizacji na rzeczywistej instalacji HA pozostaje do wykonania.
