# Local job board architecture

React and Material UI provide the board. FastAPI serves the built frontend and the API on one loopback address. This keeps browser requests same-origin and avoids a separate reverse proxy. FastAPI restricts host headers and requires the exact browser origin on writes. Keep the unauthenticated app local. Reassess the security model before introducing any remote access.

SQLAlchemy owns SQLite connection configuration, including foreign key enforcement. Alembic manages schema revisions. The first revision establishes the migration baseline. Design job and import tables after reviewing representative workbook rows and identifying stable posting keys.

The previous Flask, TiDB, AWS and AI implementation is available in Git history. Existing remote data stays outside this migration. Inventory and verify backups before any separately authorized remote cleanup.
