# CareerLift

CareerLift is a local-first application tracker. The main **Job Search** page combines application counts, a prioritized **Up next** queue, and a searchable job board. **Sync Sheets** reads the Claude and ChatGPT tabs of your Job Search spreadsheet. **Scan with Career Ops** is an optional source of public postings. The board shows how many openings both sources found.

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

## Filter and chart your search

The **Filters** panel narrows the charts and the job board together. Search by role, company, or location, or filter by source, status, and country. The country comes from the sheet's `country` column; jobs without one appear as **Not specified**. Select **Reset filters** to show every job again.

Three charts follow the filters: applications submitted per week over the last eight weeks, jobs by status, and jobs by country (the six most common, with the rest grouped as **Other**). Hover a bar to see its exact count.

## Connect Job Search

1. In your Google Cloud project, enable the Google Sheets API, configure the OAuth consent screen for your account, and create a **Desktop app** OAuth client. Save the downloaded JSON somewhere outside this checkout.
2. Take the spreadsheet ID from the Job Search URL. It is the segment between `/spreadsheets/d/` and `/edit`. From `backend`, with the virtual environment active, set the ID and run the connection command:

   ```sh
   export CAREERLIFT_GOOGLE_SPREADSHEET_ID="YOUR_SPREADSHEET_ID"
   python -m app.connect_google /path/outside/the/checkout/desktop-client.json
   ```

   In PowerShell, set the variable with `$env:CAREERLIFT_GOOGLE_SPREADSHEET_ID = "YOUR_SPREADSHEET_ID"` instead.

3. Approve read-only access in the browser. CareerLift saves the authorization in the OS credential store and verifies that Google can read both tabs. Start or restart `python -m app` from the same shell, open **Job Search**, and click **Sync Sheets**.

The app requests the read-only Google Sheets scope and reads only the configured spreadsheet's `Claude daily job search` and `ChatGPT daily job search` tabs. Each click fetches current rows and displays a summary for both tabs. Application status and notes stay local. A Google OAuth app in Testing mode can issue refresh tokens that expire after seven days. If consent expires or is revoked, rerun the connection command.

### When Google consent succeeds but sync fails

- **Enable the Google Sheets API.** In Google Cloud, select the project that owns the Desktop OAuth client and enable **Google Sheets API** under **APIs & Services**. Once it shows as enabled, retry **Sync Sheets**.
- **Check the spreadsheet ID and account.** Use the part of the Job Search URL between `/spreadsheets/d/` and `/edit`, and confirm you can open the sheet with the same Google account you used to authorize CareerLift. If you correct the ID, set it in your launch terminal, run `app.connect_google` for that ID, and restart CareerLift.
- **Check that both tabs are in a native Google Sheets file.** If Job Search is an uploaded Excel workbook opened in Sheets, save a Google Sheets copy and use its ID. The tab names must match the names above.

## Discover jobs with Career Ops

CareerLift supports the standalone scanner at upstream revision `7c30a033beb25cfa63bcebc44991c6af21148cc0`. Install it as a separate checkout using Node.js 24. From the CareerLift repository root:

```sh
git clone https://github.com/career-ops-hq/career-ops.git ../career-ops
git -C ../career-ops checkout 7c30a033beb25cfa63bcebc44991c6af21148cc0
```

From the new `career-ops` checkout, install its npm dependencies. The public API scanner works without a browser package download, so run `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install` on Bash, or set `$env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD = "1"` and run `npm install` on PowerShell.

Create a trusted `portals.yml` outside CareerLift. Start with one or two public ATS boards. For example:

```yaml
tracked_companies:
  - name: Datadog
    careers_url: https://job-boards.greenhouse.io/datadog
    provider: greenhouse
    enabled: true
job_boards: []
```

In the shell used to start CareerLift, configure the two absolute paths. On Bash:

```sh
export CAREERLIFT_CAREER_OPS_CHECKOUT="/absolute/path/to/career-ops"
export CAREERLIFT_CAREER_OPS_PORTALS="/absolute/path/to/portals.yml"
```

On PowerShell:

```powershell
$env:CAREERLIFT_CAREER_OPS_CHECKOUT = "C:\path\to\career-ops"
$env:CAREERLIFT_CAREER_OPS_PORTALS = "C:\path\to\portals.yml"
```

From CareerLift's `backend`, apply `python -m alembic upgrade head` and restart `python -m app`. Click **Scan with Career Ops** on Job Search. The scanner needs outbound access to your selected public job boards. CareerLift gives each scan a temporary data directory and imports the public listing fields from its scan history.

When a direct posting URL or employer-scoped requisition ID matches a saved job, CareerLift adds the discovery source to that job. If the role and employer match and the locations are compatible but the identifiers are inconclusive, **Review matches** lets you compare the links, link the incoming listing to a saved job, or keep it separate. The scan summary distinguishes added, matched, and review rows. Existing application statuses, notes, and history stay with their saved jobs.

Optional job discovery is powered by [Career Ops](https://github.com/career-ops-hq/career-ops), created by Santiago Fernández de Valderrama (`@santifer`) and the Career Ops contributors. Their code is [MIT-licensed](https://github.com/career-ops-hq/career-ops/blob/7c30a03/LICENSE).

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
