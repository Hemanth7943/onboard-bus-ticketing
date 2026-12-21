# On-Board Digital Bus Ticketing System — College Prototype

This repository is a college engineering prototype for bus QR boarding, sample fare quotes, simulated or Razorpay TEST MODE checkout, digital tickets, and bus movement demonstrations. It seeds 401M plus five illustrative route examples and supports importing an offline Namma BMTC-derived GTFS archive. **This is not an official BMTC service; no BMTC integration or approval is claimed.** The extra routes' intermediate stops, distances, and fares are sample values and are not verified transit data. Imported route data is unofficial, may be incomplete, and does not identify individual physical buses.

## Contents

- [Features and architecture](#features-and-architecture)
- [Folder structure](#folder-structure)
- [Database tables and relationships](#database-tables-and-relationships)
- [Windows installation and startup](#windows-installation-and-startup)
- [Environment variables](#environment-variables)
- [Passenger demonstration](#passenger-demonstration)
- [Administrator demonstration](#administrator-demonstration)
- [Payments and QR validation](#payments-and-qr-validation)
- [Tests and verified results](#tests-and-verified-results)
- [Security, privacy and limitations](#security-privacy-and-limitations)
- [Troubleshooting](#troubleshooting)
- [College demonstration checklist](#college-demonstration-checklist)

## Features and architecture

The Flask application uses an application factory, MVC separation, and service modules:

- **Models** describe persisted users, routes, stops, buses, payments, tickets and location events using Flask-SQLAlchemy.
- **Views** are Jinja templates in `app/templates/`; CSS and browser JavaScript live in `app/static/`. Bootstrap and QR/scanner libraries are loaded from third-party CDNs.
- **Controllers** are Flask blueprints in `app/controllers/`. They render web pages and expose JSON endpoints under `/api/v1/`.
- **Services** in `app/services/` contain domain logic. Fare calculation, payment verification, ticket issuance/validation, QR token handling, location events and expiry are separate services.
- **Configuration** is read by `config.py` from environment variables and `.env`; `run.py` creates the Flask application and shell context.

The journey is validated on the server. Bus QR tokens resolve to a registered bus and its active route. Fares use ordered route stops and cumulative demonstration fares stored in integer paise. The browser cannot set the authoritative fare. A pending payment is saved before checkout; simulation is clearly marked and collects no money. Razorpay is restricted to TEST MODE keys. A ticket is issued only after successful simulation or verified provider evidence. Ticket QR scans are checked against the payment, ticket, owner, bus, route, stop order and expiry in the database.

`LocationService` can advance the demonstration bus along its configured ordered stops, or accept authorized LIVE bus location updates when configured. For LIVE mode, set `BUS_LOCATION_MODE=LIVE`, assign latitude/longitude coordinates to the active route stops, and have the bus tracker or authenticated conductor send `POST /api/v1/location/live` with `bus_number`, `latitude`, `longitude`, and optional `speed_kmh`. GPS positions within the configured stop geofence are recorded as stop arrivals. Passenger ticket and booking pages poll the latest bus position and the owner's ticket status.

A confirmed arrival at a paid ticket's destination starts the configured five-minute grace period for every ticket in that booking. After the deadline, the server marks the ticket expired during normal requests (including ticket status/QR validation); use or schedule `flask --app run:app expire-tickets` to persist expiry while the site is idle. In the default `SIMULATED` mode, the admin location page advances the demo bus and exercises the same arrival-to-expiry path without real GPS data.

## Folder structure

```text
onboard-bus-ticketing/
|-- .env.example                 # Environment template; contains placeholders only
|-- .gitignore                   # Excludes local secrets, databases, virtualenvs and caches
|-- README.md
|-- config.py                    # Development, testing, MySQL testing and production config
|-- requirements.txt
|-- run.py                       # Flask application and CLI import target: run:app
|-- seed_demo_data.py            # Idempotent sample route/bus data seeder
|-- scripts/
|   `-- import_namma_gtfs.py     # Import route and stop patterns from a local GTFS zip
|-- data/
|   |-- demo_route_config.json   # Original 401M sample bus, route, stops and fares
|   `-- sample_routes.json       # Five clearly marked illustrative route examples
|-- migrations/                  # Alembic/Flask-Migrate schema revisions
|   |-- env.py, alembic.ini
|   `-- versions/                # Initial schema and Phase 3-8 revisions
|-- app/
|   |-- __init__.py              # Application factory and extensions/blueprints
|   |-- commands.py              # init-db, seed-data, create-admin, expire-tickets
|   |-- extensions.py            # SQLAlchemy, Migrate, Flask-Login, CSRF protection
|   |-- controllers/             # admin, api, auth, errors, main, passenger
|   |-- forms/                   # Authentication and passenger profile WTForms
|   |-- models/                  # base, user, route, bus, ticket/payment
|   |-- services/                # bus, fare, payment, QR, ticket, location, expiry, system, user
|   |-- static/
|   |   |-- css/style.css
|   |   `-- js/                  # main.js and boarding.js (scan, quote, checkout UI)
|   |-- templates/               # Jinja views: admin, auth, errors, main, passenger
|   `-- utils/                   # Role and ownership authorization helpers
`-- tests/                       # Pytest unit, service, API, integration and regression tests
```

## Database tables and relationships

| Table | Purpose and relationships |
| --- | --- |
| `users` | Passenger, conductor and administrator accounts. A user can own many tickets and payments; conductor-issued tickets can reference a conductor. Passwords are stored as password hashes. |
| `routes` | Route code, name, endpoints, distance and active state. A route has ordered `route_stops`, buses, tickets and location events. |
| `stops` | Stop code/name, optional coordinates and active state. A stop can appear in many routes through `route_stops`, and can be a ticket source/destination or location-event stop. |
| `route_stops` | Route/stop junction with unique route sequence, distance from origin and cumulative sample fare in paise. The route and stop foreign keys are constrained. |
| `buses` | Bus number, registration, model, depot, capacity, status, private QR token and assigned route. A bus has location events and tickets. |
| `payments` | Shared checkout/booking reference, passenger count, bus/route/stops, server-calculated total amount in paise, provider IDs, mode and independent payment status. The legacy `ticket_id` points to the first ticket for compatibility. |
| `tickets` | One record per passenger with unique reference and QR token, passenger, bus/route/stops, per-passenger fare in paise, ticket status, issue time, confirmed destination arrival and expiry. `payment_id` links each individual ticket to its shared payment. |
| `bus_location_events` | Persisted LIVE or SIMULATED GPS/stop-arrival events for a bus and route, with optional stop/coordinates and timestamp. |

Database migrations are kept in `migrations/`; no schema change is needed for adding routes. `seed_demo_data.py` creates/updates the original 401M demonstration bus and adds five sample route services (`500-D`, `600-F`, `410-FA`, `378`, `13`) with illustrative stops and demo fares. It preserves existing records and administrator-managed route data. Intermediate stops, distances and fares in `data/sample_routes.json` are unverified demo values. Demo registrations use `DEMO-...` values and are not real fleet registrations.

### Import additional routes from the public GTFS project

The importer reads a GTFS zip already saved on your computer; it does not make an outbound network request. Download the archive from the [unofficial Namma BMTC-derived GTFS repository](https://github.com/Vonter/bmtc-gtfs) (its README links `gtfs/bmtc.zip`), then run from the project directory in PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts\import_namma_gtfs.py "C:\Users\YOURNAME\Downloads\bmtc.zip"
```

The importer adds route codes and one ordered stop pattern per route, choosing the longest trip in the feed. It leaves routes already in the database untouched, so it does not replace 401M or the sample routes. It creates `DEMO-GTFS-...` application records so imported route codes can use the existing bus QR and booking flow; those rows are placeholders, not real BMTC vehicles. Imported fares are distance-based *sample* fares in paise, not provider fare information.

The GTFS repository says its source is the Namma BMTC app, that timetable/stop data may be inaccurate, and that only routes with functional live tracking are included; absent routes may still operate. Thus this importer does not add “every BMTC bus” or establish a complete current route list. BMTC needs to supply an authoritative route and vehicle register for that. The source repository lists an Open Database License (ODbL) and attribution/share-alike obligations; review its current license before redistributing imported data. Example route labels are also listed at [BMTC Ride](https://bmtcride.in/routes); their sample stop sequences here are illustrative only.

## Windows installation and startup

### Prerequisites

- Windows 10/11 and PowerShell.
- Python 3.10 or later (the current project test environment used Python 3.13).
- MySQL 8 for the default development setup. SQLite can be used for a local prototype run as described below.
- Internet access for installing packages and loading Bootstrap, icons, browser QR scanning/printing libraries, and optional Razorpay Checkout from their CDNs.

Open PowerShell in the project directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

If PowerShell blocks virtual-environment activation, allow scripts for this PowerShell process only, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Generate a local secret key and put the result in the `SECRET_KEY` line of `.env` (do not commit `.env`):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

### Create a MySQL database

Start MySQL 8, then open its command-line client as a MySQL administrator:

```powershell
mysql -u root -p
```

In the MySQL prompt, choose a strong unique password and create the application database/user. Use the same values in `.env`:

```sql
CREATE DATABASE bmtc_401m_ticketing CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'bmtc_admin'@'127.0.0.1' IDENTIFIED BY 'SET_A_PRIVATE_DATABASE_PASSWORD';
GRANT ALL PRIVILEGES ON bmtc_401m_ticketing.* TO 'bmtc_admin'@'127.0.0.1';
FLUSH PRIVILEGES;
EXIT;
```

Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD`, and `MYSQL_DATABASE` in `.env`. The provided `DATABASE_URL` setting uses these values. If your password contains URL-reserved characters, URL-encode it in `DATABASE_URL` or use a password that is safe in a URL; never paste database credentials into source code or commit them.

### Migrate, seed, create an administrator, and start

With the virtual environment active and `.env` configured:

```powershell
flask --app run:app db upgrade
flask --app run:app seed-data
flask --app run:app create-admin
python run.py
```

`create-admin` prompts for username, email, full name and a hidden password with confirmation. The command does not use a bundled administrator password. To print available commands:

```powershell
flask --app run:app --help
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). On the admin account, use the dashboard to manage the bus, route, sample fares, printable QR and simulated movement. A passenger can register at `/auth/register` or use the administrator-created passenger account.

### SQLite-only local run (no MySQL service)

This is useful for a local demonstration when MySQL is unavailable. In the same PowerShell session, use a persistent SQLite file; do not use the in-memory testing database for separate CLI commands:

```powershell
New-Item -ItemType Directory -Force instance | Out-Null
$env:FLASK_ENV = "development"
$env:DATABASE_URL = "sqlite:///C:/FULL/PATH/TO/onboard-bus-ticketing/instance/demo.db"
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
flask --app run:app db upgrade
flask --app run:app seed-data
flask --app run:app create-admin
python run.py
```

Replace `C:/FULL/PATH/TO/onboard-bus-ticketing` with the actual absolute project path. Keep this database file local; it is ignored by Git. MySQL-specific integration tests require MySQL and are not exercised by this SQLite run.

## Environment variables

`.env.example` is the template. Empty Razorpay values intentionally select simulated payments. Replace the secret/database placeholders locally; none of them is an application credential.

| Variable | Purpose |
| --- | --- |
| `FLASK_ENV` | Selects `development`, `testing`, or `production`; development is the default for local startup. |
| `FLASK_APP` | Flask CLI app filename setting. The documented commands explicitly use `--app run:app`. |
| `FLASK_DEBUG` | Example development debug flag. Do not run debug mode in a public/production deployment. |
| `SECRET_KEY` | Flask session and CSRF signing secret. Set a private random value; production startup rejects a missing value. |
| `RAZORPAY_KEY_ID` | Optional Razorpay public **test** key, beginning `rzp_test_`. |
| `RAZORPAY_KEY_SECRET` | Optional server-only Razorpay test secret. Never put it in browser code or share it. |
| `RAZORPAY_WEBHOOK_SECRET` | Optional secret for verifying Razorpay webhook signatures. Configure only if webhooks are enabled. |
| `BUS_LOCATION_MODE` | `SIMULATED` for reproducible admin-controlled route steps; `LIVE` for authorized bus-location ingestion. |
| `BUS_STOP_DISTANCE_THRESHOLD_METERS` | Distance threshold used to associate bus GPS coordinates with a configured stop. |
| `BUS_MAX_LOCATION_SPEED_KMH` | Maximum accepted location speed/jump threshold. |
| `BUS_LOCATION_STALE_SECONDS` | Age after which the last location event is reported as stale. |
| `TICKET_ARRIVAL_GRACE_MINUTES` | Arrival-to-expiry grace period; default is five minutes. |
| `MAX_PASSENGERS_PER_BOOKING` | Maximum passengers per group payment; defaults to 6. |
| `MYSQL_HOST`, `MYSQL_PORT` | MySQL host and port. |
| `MYSQL_USER`, `MYSQL_PASSWORD`, `MYSQL_DATABASE` | MySQL application account and database. |
| `DATABASE_URL` | Optional full SQLAlchemy connection URL; it takes precedence over the composed MySQL URL. |
| `DEMO_BUS_ROUTE` | Sample route code; default `401M`. |
| `DEMO_BUS_OPERATOR` | Display/operator label; default `BMTC`. This is not an integration. |
| `COLLEGE_PROTOTYPE_MODE` | Enables the prototype/demo notice shown by the UI. |
| `PORT` | Local server port used by `python run.py`; default `5000`. |

`MYSQL_TEST_DATABASE` and `MYSQL_TEST_DATABASE_URL` can override the MySQL test target when running MySQL integration tests. They are not needed for the ordinary SQLite-backed pytest suite.

## Passenger demonstration

1. Register or sign in as a passenger.
2. Open **Board Bus** or `/board`. The seeded bus QR print page contains a QR linking to the boarding page with the opaque bus token. Bus QR printing is available to an administrator from **Admin tools → Bus QR print**. A passenger may scan it using the browser camera or select the active bus manually.
3. Camera access requires a compatible browser, a camera, permission, and a secure context (localhost is treated as secure; a hosted site needs HTTPS). If permission/device access fails, use manual bus selection.
4. Confirm the displayed bus number, route and ordered stops. Pick a source stop and a later destination stop in the route direction. Stops outside the currently assigned route, equal stops and reversed selections are rejected by the server.
5. Choose **Continue** to request a server-side sample fare quote. The review shows route, source, destination and the returned fare. Fares are demonstration values and are not official transit fares.
6. Select a positive passenger count (maximum from `MAX_PASSENGERS_PER_BOOKING`, default 6). Review the per-person sample fare and server-calculated total. One pending payment is created for the total amount.
7. Choose **Proceed to payment**. In simulation mode, select a simulated success/failure/cancellation. Successful simulation is labelled and collects no money. Only successful verification issues one independent ticket per passenger; each has its own QR and shares the booking reference.
8. The booking confirmation shows all tickets. **My Tickets** lists them individually with the bus, ticket reference, journey, per-passenger fare, issue time, payment, ticket status, and ticket QR. Passenger history and ticket detail are owner-scoped.
9. A conductor/admin scanner can validate each unexpired paid ticket QR independently. An expired QR is rejected for reuse. Passenger ticket views show only `VALID` in green and `EXPIRED` in red.

## Administrator demonstration

Sign in using the credentials created by `flask --app run:app create-admin`. The administrator dashboard links to:

- Bus 401M registration, model, depot, status, capacity and assigned route management.
- Route and stop ordering/coordinate management, plus configurable cumulative sample fares. Fare changes are stored in paise.
- Generate/print the bus QR. Rotating its token invalidates the previously printed token; print the replacement.
- Simulated bus movement. Each step advances along the assigned route and persists a location event. Advancing to a paid ticket's selected destination records arrival and starts its grace period.
- Administrator-only ticket and payment records. Payment status and ticket status are separate.

The server also expires tickets while handling requests. For a quiet system, schedule this command with Windows Task Scheduler or another process manager:

```powershell
flask --app run:app expire-tickets
```

## Payments and QR validation

### Simulated mode

Leave both `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` empty. Checkout creates a pending payment record, and the demo page offers clearly labelled simulated outcomes. A successful simulated outcome creates a ticket but does not contact a payment provider or collect funds. Failure/cancellation does not create a paid ticket. The simulator endpoint is intended only for this college prototype.

### Razorpay TEST MODE

To configure the optional provider integration, set a paired Razorpay test key ID beginning `rzp_test_` and its matching test secret in `.env`. Do not use live keys; the service rejects them. The server creates an order in paise. A callback is accepted only after server-side signature verification and provider amount, currency, order and captured-state checks. If configured, the webhook URL is `/api/v1/payments/webhook`; set the corresponding webhook secret and subscribe to the handled payment events. Do not publish or expose either secret. Provider checkout requires network access and valid test credentials. No real or test payment is implied by this documentation.

### QR types

- **Bus QR:** contains an opaque, random server-stored token. The API resolves that token and checks the bus and active assigned route. The printable QR page is a demonstration artifact, not a BMTC-issued code.
- **Ticket QR:** contains a separate secure ticket token. It does not prove validity on its own; the backend verifies the stored paid journey and current expiry on every scan. A screenshot or browser-supplied ticket status is not trusted.

## Tests and verified results

Activate `.venv` and run all collected tests:

```powershell
python -m pytest -q --basetemp .pytest_cache/phase11-tmp
```

For verbose output:

```powershell
python -m pytest -v --basetemp .pytest_cache/phase11-tmp
```

Run a phase-specific regression group, for example:

```powershell
python -m pytest -q --basetemp .pytest_cache/phase11-tmp tests/test_phase4_bus_qr.py tests/test_phase5_fares.py tests/test_phase6_payments.py tests/test_phase7_tickets.py tests/test_phase8_location_expiry.py tests/test_phase9_admin_ui.py tests/test_phase10_security_e2e.py
```

The current enhancement verification run reported **113 passed, 0 failed, 3 skipped** with `\.venv\Scripts\pytest.exe --basetemp .pytest-enhancement -q`. The skipped cases require a local MySQL 8 service/database; the regular test fixtures use isolated SQLite. Added coverage exercises group fare multiplication, invalid passenger counts, one-ticket-per-passenger QR issuance, callback idempotency, individual QR validation and expiry, booking confirmation, history and ownership. A CSS regression check covers the small-screen breakpoint and the two ticket-status colors. The Phase 10 test-client journey continues to cover bus lookup, route/stop checks, simulated payment, admin-controlled movement, the five-minute grace period and expired-ticket scan rejection. CSRF, authorization, payment signatures, invalid QR, database constraints, configuration and migrations are also covered. The workspace `--basetemp` avoids relying on the default Windows temp folder, which can be restricted in managed environments.

Playwright and Selenium are not project dependencies and were not installed in the environment used for the last run; that run did not include browser automation. MySQL integration cases were skipped when the configured local database was unavailable. Razorpay provider calls were tested with local fixtures, not a live external transaction/webhook. Re-run the tests in your target environment and update this result only with actual output.

## Security, privacy and limitations

- This is a **college prototype**, not a production fare collection service or an official BMTC system. Demo fares, sample stops and simulated movement are not authoritative service information.
- Development configuration has debug enabled and a development fallback secret. Set a unique `SECRET_KEY`; do not deploy with the development configuration. Production configuration requires `SECRET_KEY` and `DATABASE_URL`, disables debug, and sets secure session cookies. Production also requires HTTPS.
- Form posts use Flask-WTF CSRF protection. JSON APIs use their documented session/role checks; provider callbacks additionally require a valid provider signature, and webhook requests require the webhook signature. Treat this prototype's API/session approach as a limited demonstration security boundary, not a substitute for a production threat review.
- Passwords are hashed, secret provider keys are read server-side, payment amounts are recalculated server-side, and ticket history is owner-scoped. The app collects account/profile data such as name, phone, optional email, birth date and emergency contact; administrator pages can see account and transaction records. Avoid using real passenger data in a college demo.
- LIVE location updates use the authenticated conductor/admin session and bus/stop validation. There is no separate device credential/provisioning system in this prototype. Simulated location is preferred for reproducible demos. Passenger phone geolocation is not used as bus location.
- No rate limiting, multi-factor authentication, production monitoring/alerting, retention/deletion workflow, offline QR verification, real transit feed, fare authority, official ticket enforcement, production payment reconciliation or production deployment hardening is provided.
- Browser scanning and QR rendering, Bootstrap, icons and Razorpay Checkout depend on third-party CDN availability. A camera needs browser support and permission; use HTTPS outside localhost.
- MySQL 8 integration and real Razorpay test checkout/webhook require services and credentials not bundled with this repository. Simulated payments are local demonstrations only.

## Troubleshooting

| Symptom | Checks |
| --- | --- |
| `ModuleNotFoundError` during startup | Activate `.venv` and run `python -m pip install -r requirements.txt`. |
| Pytest cannot create its default Windows temp directory | Use the documented command with `--basetemp .pytest_cache/phase11-tmp`; this keeps pytest temporary files inside the project workspace. |
| Database connection refused/access denied | Confirm MySQL is running; verify host/port, database and account grants. Check that `DATABASE_URL`, if set, matches the individual MySQL fields. |
| `Unknown database` | Create `bmtc_401m_ticketing` in MySQL before running migrations. |
| Migration error on a fresh database | Confirm the app uses the expected `.env` and database URL, then run `flask --app run:app db upgrade` from the project root. Do not point a destructive test at a real database. |
| Route/bus missing or no stops available | Run `flask --app run:app seed-data`, then refresh. Confirm bus 401M has an active assigned route and the route has ordered active stops. |
| Admin sign-in unavailable | Run `flask --app run:app create-admin` and create/update an administrator interactively. There is no default password. |
| Bus QR invalid or old printed code stops working | Generate/print the current QR from Admin tools. If the QR credential was rotated, discard the previous print. |
| Browser cannot scan | Open on localhost or HTTPS, allow camera access, check that the QR library CDN loaded, or use manual active-bus selection. |
| Fare quote rejected | Check that source/destination are active stops on the assigned route, destination follows source, and cumulative demo fares are present and non-decreasing. |
| Razorpay checkout unavailable | Leave both keys blank for labelled simulation, or configure a matching `rzp_test_` key pair and allow provider CDN/network access. Never copy a secret into browser code. |
| No automatic ticket expiry while idle | Request-driven expiry runs on traffic. Run/schedule `flask --app run:app expire-tickets` to persist expiry while the site is otherwise idle. |
| MySQL tests skip | Start MySQL 8 and create/configure the isolated `bmtc_401m_test` database, then rerun pytest. Do not use production data for the integration test target. |

## College demonstration checklist

- [ ] Confirm the UI and presentation call this a college prototype and do not claim official BMTC integration or approval.
- [ ] Start MySQL (or use the documented local SQLite alternative), activate `.venv`, migrate and seed the database.
- [ ] Create the administrator interactively; do not put a password in slides, code, screenshots or this README.
- [ ] Sign in as admin, confirm bus number `401M`, and check the active route and ordered sample stops.
- [ ] Set location mode to `SIMULATED`; confirm the five-minute grace period setting.
- [ ] Generate and print the bus QR. Use a passenger browser on localhost/HTTPS with camera permission, or demonstrate manual bus selection.
- [ ] Select a valid source/destination and show the server-generated sample/demo fare before checkout.
- [ ] Demonstrate simulated success and point out that it is simulated and collects no money.
- [ ] Open the resulting ticket and show the ticket QR, journey, payment and green `VALID` status; validate the QR as a conductor/admin.
- [ ] Advance the simulated bus through the ticket destination. Show the ticket remains valid during the five-minute grace period, then use a controlled automated test clock or wait for expiry and show red `EXPIRED` plus rejected reuse.
- [ ] Show the ticket in passenger history and, if appropriate, the authorized admin ticket/payment views.
- [ ] State any unavailable MySQL, camera/CDN, Playwright or Razorpay test dependencies honestly. Do not present sample route/fare/GPS data as official or a simulated payment as a real payment.
