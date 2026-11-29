# CareerLift

CareerLift is a local-first personal job board. The current release opens the board shell, checks the local SQLite database, and can import offline job rows from both Google Sheets tabs. Live sync and displaying saved jobs in the board are upcoming.

React, TypeScript, and Material UI power the frontend. FastAPI serves the UI and API from one loopback address. SQLAlchemy connects to SQLite, and Alembic manages database migrations. SQLite lives outside the checkout. The app runs locally without sign-in, Docker, cloud credentials, or AI services.

## Run locally

Use Python 3.12, Node.js 20 or newer, and npm. From the repository root, build the frontend and create a Python virtual environment:

```sh
cd frontend
npm ci
npm run build
cd ../backend
python -m venv .venv
```

Activate the virtual environment with `source .venv/bin/activate` on Bash or `.venv\Scripts\Activate.ps1` on PowerShell. From `backend`, install dependencies, apply the SQLite migrations, and start CareerLift:

```sh
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app
```

Open `http://127.0.0.1:8000` on the same machine. The board checks database readiness at `/api/health`.

## Import job rows locally

Apply the latest Alembic migrations first. From `backend`, pass the exact tab name and a local JSON file containing an array of rows. The first row contains the column names, and the rest contain values in that order.

```sh
python -m app.import_jobs "Claude daily job search" /path/to/rows.json
```

The other supported tab is `ChatGPT daily job search`. The importer reports added and matched rows plus validation errors by spreadsheet row number. A run with row errors saves valid rows and exits with a nonzero status. Re-running an import preserves the job's local status and notes. This command works with offline data while direct Google Sheets authorization and sync are being built.

## Development

See [local development](docs/DEVELOPMENT.md) for database paths, tests, and pre-commit hooks. See [architecture](docs/ARCHITECTURE.md) for how the local service is secured.
