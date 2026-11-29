# Local job board architecture

React and Material UI provide the workspace home at `/` and the job board at `/jobs`. FastAPI serves the built frontend and the API on one loopback address. This keeps browser requests same-origin and avoids a separate reverse proxy. FastAPI restricts host headers and requires the exact browser origin on writes. Keep the unauthenticated app local. Reassess the security model before introducing any remote access.

SQLAlchemy owns SQLite connection configuration, including foreign key enforcement. Alembic manages schema revisions. SQLite stores personal workspaces, jobs, and source listings. Both pages use the same database, and Google Sheets remains a read-only source for job listings.

The previous Flask, TiDB, AWS and AI implementation is available in Git history. Existing remote data stays outside this migration. Inventory and verify backups before any separately authorized remote cleanup.
