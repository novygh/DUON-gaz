# DUON Gaz 0.5.6 — diagnostyka i powiadomienia

## Co nowego
- Jedno natywne, trwałe powiadomienie HA w centrum powiadomień, bez YAML i bez zależności od telefonu. Aktualizacja przy zmianie problemu; automatyczne usunięcie po odzyskaniu sprawności.
- Nowa encja diagnostyczna **Diagnostyka synchronizacji** (unique_id: `duon_gaz_sync_diagnostics`), domyślna nazwa encji zależy od rejestru HA. Stany: OK, Ostrzeżenie, Błąd, Oczekiwanie, Outlook niepołączony. Atrybuty zawierają listę kodów z instrukcjami, statusy, daty i ostrzeżenie o nieaktualności kosztów.
- Błędy Outlook, autoryzacji, pobrania PDF, parsowania, atomowego zapisu, rozpoznania taryfy i publikacji Recorder. Nieznane pisma o taryfie z rozpoznawalną nazwą załącznika lub tematem nie są cicho ignorowane; ponowienie podczas następnej synchronizacji. Wiadomość bez PDF i jawnie nazwany plik faktury o nieobsługiwanym formacie blokują paczkę. Diagnostyka zawiera etap blokady, wersję parsera i krótki odcisk PDF (bez nazwy pliku).
- Kontrola braku faktury: po wykryciu trzech kolejnych pełnych miesięcy, ostrzeżenie od 15. dnia po końcu następnego oczekiwanego miesiąca. Bez rozpoznanego cyklu miesięcznego brak alarmu z tego tytułu.
- Trwały znacznik oczekującej publikacji w magazynie, zapisywany atomowo razem z importem. Odczyt zmiany taryfy lub faktury oraz zapisane oczekiwanie umożliwiają ponowienie także przy braku nowych wiadomości. Wykorzystano istniejące zdarzenia godzinowe Recorder oraz startup/dzienną synchronizację. Brak dodatkowego ciągłego pollingu.
- Brak zmiany identyfikatorów istniejących encji/statystyk, kalibracji, taryf ani danych źródłowych.

## Diagnostyka
W HA otwórz urządzenie DUON Gaz → Diagnostyka synchronizacji. Sprawdź `problemy`, `koszty_moga_byc_nieaktualne`, `ostatnia_faktura_do`, `termin_kontrolny_faktury`, `status_outlook`, `status_taryfy`, `aktywna_taryfa`, `ostatnia_publikacja`, `publikacja_oczekuje`. Powiadomienie podaje kod i zalecane działanie. Szczegóły techniczne dostępne lokalnie w dzienniku HA. Nie publikuj pliku core.config_entries ani tokenów.

| Kod | Znaczenie |
|---|---|
| auth / graph | autoryzacja lub dostęp Outlook |
| attachments / pdf_probe / invoice_preflight | pobranie, odczyt lub format PDF |
| invoice_commit / store_commit | etapowanie lub potwierdzenie zapisu |
| tariff | nierozpoznana lub niespójna taryfa |
| missing_invoice | przekroczony termin kontrolny cyklu miesięcznego |
| canonical_refresh | oczekująca lub nieudana publikacja kosztów |
| unexpected | inny błąd synchronizacji |

## Aktualizacja
Zainstaluj przez HACS i uruchom ponownie HA. Nie usuwaj danych. Przy zdrowej istniejącej instalacji nie powinno być powiadomienia o błędzie. Nie zmieniaj poprawnej taryfy dla testu. Nowy sensor nie wymaga konfiguracji. Powiadomienia są lokalne w HA, nie są powiadomieniami push na telefon.

## Ograniczenia
Kontrola braku faktury nie zna umownych terminów wysyłki, a nierozpoznany nadawca lub temat może być wykryty dopiero po terminie kontrolnym. Dokumenty nieobsługiwanego typu nadal wymagają rozszerzenia parsera. Nowy sensor i powiadomienia oraz rzeczywiste odzyskiwanie przerwanej publikacji wymagają testu na HA; testy jednostkowe nie zastępują tej weryfikacji. Istniejąca pierwsza ręczna publikacja kanoniczna dla nowych instalacji nie została zmieniona.
