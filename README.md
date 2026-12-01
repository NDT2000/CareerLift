# CareerLift

CareerLift is a local-first application tracker. The main **Job Search** page combines application counts, a prioritized **Up next** queue, and a searchable job board. **Sync Sheets** reads the Claude and ChatGPT tabs of your Job Search spreadsheet and reports added, matched, and rejected rows.

React, TypeScript, and Material UI power the frontend, which builds with Vite. FastAPI serves the UI and API from one loopback address. SQLAlchemy connects to SQLite, and Alembic manages database migrations. SQLite lives outside the checkout. The app runs locally without sign-in, Docker, cloud credentials, or AI services.

## Run locally

Use Python 3.12, Node.js 24.15 or newer on the 24 LTS line, and npm. From the repository root, build the frontend and create a Python virtual environment:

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

Open `http://127.0.0.1:8000` on the same machine. Existing `/jobs` links also open Job Search. Select **Workspaces** to create or view personal workspaces at `/home`.

## Track applications

1. Select a job title and set its status to **Ready to apply**. Add a deadline and notes as needed, then save. The job appears in **Up next**, with the earliest known deadline first. Past-due jobs remain available on the board.
2. Once you submit the application, open the job from **Up next** and set it to **Applied**. Confirm the submission date and save. The overview counts the application by its first submission date, even as its status changes later.
3. Reopen the same job to see its status history or update your notes. This week's count starts on Monday in your browser's local time. **In progress** includes Applied, Interviewing, and Offer.

A deadline entered in CareerLift takes precedence over spreadsheet dates. For automatic deadline reminders, format the sheet's `deadline` column as `YYYY-MM-DD`. CareerLift uses the earliest recognized date across the job's source rows. Your status, submission date, deadline override, and notes stay in SQLite during syncs.

## Connect Job Search

1. In your Google Cloud project, enable the Google Sheets API, configure the OAuth consent screen for your account, and create a **Desktop app** OAuth client. Save the downloaded JSON somewhere outside this checkout.
2. Take the spreadsheet ID from the Job Search URL. It is the segment between `/spreadsheets/d/` and `/edit`. From `backend`, with the virtual environment active, set the ID and run the connection command:

   ```sh
   export CAREERLIFT_GOOGLE_SPREADSHEET_ID="YOUR_SPREADSHEET_ID"
   python -m app.connect_google /path/outside/the/checkout/desktop-client.json
   ```

   In PowerShell, set the variable with `$env:CAREERLIFT_GOOGLE_SPREADSHEET_ID = "YOUR_SPREADSHEET_ID"` instead.

3. Approve read-only access in the browser. CareerLift uses the OS credential store for the saved authorization. Start or restart `python -m app` from the same shell, open **Job Search**, and click **Sync Sheets**.

The app requests the read-only Google Sheets scope and reads only the configured spreadsheet's `Claude daily job search` and `ChatGPT daily job search` tabs. Each click fetches current rows and displays a summary for both tabs. Application status and notes stay local. A Google OAuth app in Testing mode can issue refresh tokens that expire after seven days. If consent expires or is revoked, rerun the connection command.

## Import job rows locally

Apply the latest Alembic migrations first. From `backend`, pass the exact tab name and a local JSON file containing an array of rows. The first row contains the column names, and the rest contain values in that order.

```sh
python -m app.import_jobs "Claude daily job search" /path/to/rows.json
```

The other supported tab is `ChatGPT daily job search`. The importer reports added and matched rows plus validation errors by spreadsheet row number. A run with row errors saves valid rows and exits with a nonzero status. Re-running an import preserves the job's local status and notes. Use this command to test or import offline data without Google authorization.

## Earlier application

The workspace home now runs on FastAPI and SQLite. Resume analysis and the learning tracker still need to be ported from the original implementation. Existing TiDB workspace data requires a separate import. The original source is preserved in [the pre-refactor revision](https://github.com/NDT2000/CareerLift/tree/3e029c3).

## Development

See [local development](docs/DEVELOPMENT.md) for database paths, tests, and pre-commit hooks. See [architecture](docs/ARCHITECTURE.md) for how the local service is secured.
