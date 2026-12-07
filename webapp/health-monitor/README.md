# Health Monitor

Dashboard danych zdrowotnych (Garmin / Mi Band / ankiety SAM+VAS / ciśnienie)
— FastAPI + Postgres + React, spięte przez nginx.

## Szybki start

Wymagany [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
cp .env.example .env
# uzupełnij .env: DB_PASSWORD (dowolne) i opcjonalnie GARMIN_EMAIL/GARMIN_PASSWORD

docker compose up -d --build
```

Aplikacja jest dostępna pod **http://localhost**.

Bez danych Garmina w `.env` wszystko poza automatyczną synchronizacją działa
normalnie — możesz wprowadzać dane ręcznie w zakładce „Dane” i wypełniać
ankiety.

Zatrzymanie: `docker compose down` (dane w bazie zostają w wolumenie
`postgres_data`). Pełne skasowanie danych: `docker compose down -v`.

## Synchronizacja z Garmin Connect

Jeśli podasz `GARMIN_EMAIL` i `GARMIN_PASSWORD` w `.env`, kontener `sync`
sam pobiera dziennie: tętno, HRV, SpO2, stres, sen, kroki oraz nowe
aktywności/treningi. Harmonogram (zobacz `sync/scheduler.py`):

- codziennie o 23:45 — metryki dnia,
- co 2h + 23:50 — Mi Band (import plików),
- codziennie o 23:47 — nowe aktywności (ostatnie treningi).

Przy starcie kontenera dodatkowo robi się sync ostatnich 7 dni, żeby
wyrównać ewentualną przerwę.

### Pełna historia (jednorazowo)

Garmin API nie ma sposobu, by zapytać „od kiedy mam konto”, więc backfill
skanuje wstecz dzień po dniu, aż trafi na ~90 kolejnych dni bez żadnych
danych (uznając to za okres sprzed posiadania urządzenia) — nie musisz
podawać żadnej daty.

```bash
# 1) pełna historia dziennych metryk (HR, sen, stres, SpO2, kroki)
docker compose run --rm sync python garmin_backfill.py

# 2) pełna historia aktywności/treningów
docker compose run --rm sync python garmin_activities_sync.py --full

# 3) (opcjonalnie) splity i strefy tętna dla aktywności zsynchronizowanych
#    przez --full (codzienny sync pobiera je automatycznie dla ostatnich 20)
docker compose run --rm sync python garmin_activities_sync.py --details-backfill
```

To może potrwać długo (dużo zapytań do Garmina, celowo z opóźnieniami między
requestami żeby nie dostać limitu). Postęp jest logowany na bieżąco i
zapisywany w wolumenie `sync_data` — jeśli przerwiesz komendę (Ctrl+C) lub
padnie połączenie, ponowne uruchomienie tej samej komendy wznawia od
ostatniego przetworzonego dnia zamiast zaczynać od nowa.

## Import danych z Mi Band

Wyeksportuj dane ze strony [account.xiaomi.com](https://account.xiaomi.com)
(Xiaomi Health) jako JSON i wrzuć plik(i) do folderu
`webapp/health-monitor/miband_imports/` — kontener `sync` sam je wykryje i
zaimportuje (skanowanie co 2h + o 23:50). Raz przetworzony plik nie jest
importowany ponownie.

## Czujnik środowiskowy BME280 (Raspberry Pi)

Usługa `sensors` co 60 s odczytuje temperaturę, wilgotność i ciśnienie
z BME280 na I²C (adres `0x76`, tryb wymuszony z nadpróbkowaniem T×2, P×16,
H×1) i zapisuje je do tabeli `environment`. Wartość spoza zakresu pracy
czujnika trafia do bazy jako NULL, a przy niedostępnej bazie odczyty czekają
w buforze w pamięci (do 7 dni). Kontener dostaje tylko `/dev/i2c-1`, bez
trybu privileged. Agregaty nocne (23:00–7:00, przypisane do daty poranka)
daje widok `environment_nightly`, a w aplikacji — zakładka „Środowisko”.

Na Raspberry Pi (I²C włączone w `raspi-config`):

```bash
echo "COMPOSE_PROFILES=sensors" >> .env
docker compose up -d --build
```

Na komputerze bez `/dev/i2c-1` usługa jest pomijana (profil `sensors`).

Istniejąca baza sprzed tej zmiany wymaga jednorazowej migracji:

```bash
docker compose exec -T db psql -U health -d health < backend/migrations/001_environment_bme280.sql
```

### Dane symulowane

Do testów i zrzutów ekranu tabelę można wypełnić danymi **symulowanymi**
co 1 min (10.01–03.05.2026). Trafiają one pod `sensor='bme280-sim'`, więc
nie mieszają się z prawdziwymi odczytami, a zakładka „Środowisko” oznacza
je jako symulowane:

```bash
docker compose run --rm sensors-sim              # zapis do bazy
docker compose run --rm sensors-sim --dry-run    # tylko statystyki
```

## Testy automatyczne

Moduły w Pythonie testuje pytest (38 testów): API backendu na prawdziwym
PostgreSQL, parsery importu (Mi Fitness, Garmin, ankiety, ciśnienie) i usługę
czujnika BME280. Testy API zakładają osobną bazę `health_test` w tym samym
serwerze, więc dane aplikacji pozostają nietknięte:

```bash
docker compose run --rm tests                      # wszystkie testy Pythona
docker compose run --rm tests pytest backend/tests # tylko API
```

Frontend testują Jest i React Testing Library (17 testów: komponenty, strony,
klient API):

```bash
docker compose build frontend
docker compose run --rm --no-deps -e CI=true frontend npm test -- --watchAll=false
```

## Aplikacja mobilna (Flutter)

`mobile/` to natywny klient (Android/iOS) w Flutterze/Dart, 1:1 do stron
webowych: Dashboard, Sen, Sport, Analiza, Ankieta, plus Ustawienia (na
telefonie nie ma proxy z `package.json`, więc adres backendu trzeba podać
jawnie — domyślnie `http://localhost/api`, nadpisywalne w aplikacji bez
rebuildu).

- **UI**: `MaterialApp` w ciemnym motywie, `BottomNavigationBar` + `IndexedStack`
  (bez zewnętrznego routera/state managera — każdy ekran sam pobiera dane
  przez `http` i trzyma stan przez `setState`).
- **Wykresy**: [`fl_chart`](https://pub.dev/packages/fl_chart) (odpowiednik
  Recharts z frontendu webowego).
- **Trwały adres API**: `shared_preferences` (odpowiednik `AsyncStorage` z
  wcześniejszej wersji React Native).
- Foldery platformowe `android/`/`ios/` **nie są w repo** — generuje się je
  lokalnie (`flutter create --platforms=android,ios .`), analogicznie do
  wcześniejszego Expo managed workflow.

Pełna instrukcja uruchomienia, budowania i publikacji w sklepach:
[mobile/README.md](mobile/README.md). Techniczny opis warstwy API i różnic
względem frontendu webowego: [docs/dokumentacja_techniczna.md](docs/dokumentacja_techniczna.md#7-aplikacja-mobilna-flutter).

## Struktura

- `backend/` — FastAPI + SQL (`init.sql`), API na porcie 8000
- `frontend/` — React (CRA), dev server na porcie 3000
- `mobile/` — klient mobilny (Flutter) na ten sam backend, zobacz [mobile/README.md](mobile/README.md)
- `sync/` — pobieranie danych z Garmin/Mi Band do Postgresa
- `sensors/` — odczyt BME280 (I²C) do tabeli `environment` + generator danych symulowanych
- `nginx/` — reverse proxy, jedyny publiczny port (80): `/` → frontend, `/api/` → backend

## Dokumentacja

Pełny, techniczny opis całego systemu (architektura, model danych, referencja
API, frontend, mobile, synchronizacja, infrastruktura) —
[docs/dokumentacja_techniczna.md](docs/dokumentacja_techniczna.md).
Materiał roboczy do pracy inżynierskiej (metodologia, wyniki korelacji,
napotkane problemy) — [docs/raport_aplikacja_health_monitor.md](docs/raport_aplikacja_health_monitor.md).
