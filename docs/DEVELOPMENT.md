# Local development

Use Python 3.12, Node.js 24.15 or newer on the 24 LTS line, and npm. Build the React frontend from the checkout:

```sh
cd frontend
npm ci
npm run build
cd ../backend
python -m venv .venv
```

Activate the Python virtual environment with `source .venv/bin/activate` on Bash or `.venv\Scripts\Activate.ps1` on PowerShell. From `backend`, install dependencies, initialize the SQLite migration baseline, and start the app:

```sh
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m app
```

Open `http://127.0.0.1:8000` on the same machine. Rebuild with `npm run build` in `frontend` after UI edits. The API and build share one origin. Check `GET /api/health` for the database readiness response.

SQLite defaults to `%LOCALAPPDATA%/CareerLift/careerlift.sqlite3` on Windows, `~/Library/Application Support/CareerLift/careerlift.sqlite3` on macOS, and `${XDG_DATA_HOME:-~/.local/share}/careerlift/careerlift.sqlite3` on Linux. Set `CAREERLIFT_DATABASE_PATH` to an absolute path outside the checkout when a separate database is needed. Use a private directory for application data.

## Checks

From `backend`, run `python -m pytest` and `python -m ruff check .`. From `frontend`, run `npm run build` for TypeScript checking and the Vite build, and `npm test` for Vitest. Install Gitleaks 8.30 or newer and put it on PATH. From the checkout root with the Python virtual environment active, run `pre-commit install` to set up staged secret and lint checks.

Run a redacted history scan with `gitleaks git --redact=100 --log-opts="--all --full-history"`. Historical TiDB credentials were previously identified. Revoke them if valid. Use `gitleaks dir --redact=100` to check the current files.
