# Local job board architecture

React and Material UI provide Job Search at `/` (also available at `/jobs`) and workspaces at `/home`. FastAPI serves the built frontend and the API on one loopback address. This keeps browser requests same-origin and avoids a separate reverse proxy. FastAPI restricts host headers and requires the exact browser origin on writes. Keep the unauthenticated app local. Reassess the security model before introducing any remote access.

SQLAlchemy owns SQLite connection configuration, including foreign key enforcement. Alembic manages schema revisions. SQLite stores workspaces, jobs, discovery source listings, and application status changes. The application update commits the current status and its history together. Google Sheets imports update discovery records. The Job Search overview derives counts from the saved submissions and deadlines using the browser's calendar.

Career Ops runs as an optional standalone Node process using a configured checkout and a temporary scan directory. CareerLift reads the scan receipt and imports listed rows from its scan history. Confirmed matches add source records to the same job. Potential matches stage the incoming row until the user links it or saves it separately. Both decisions preserve existing application records.

The previous Flask, TiDB, AWS and AI implementation is available in Git history. Existing remote data stays outside this migration. Inventory and verify backups before any separately authorized remote cleanup.
