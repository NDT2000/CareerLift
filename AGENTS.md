# CareerLift development

- Use the existing checkout. After each completed implementation step, update the README to reflect user-facing changes, verify the changes, commit them, and push to the current working branch in NDT2000/CareerLift. Get approval before merging.
- CareerLift runs on loopback with synthetic data during development. Keep application data outside Git. Do not expose an unauthenticated instance or bypass host and origin checks.
- Keep credentials, job-search spreadsheets, resumes, databases, backups, and logs out of Git and tool output. Use placeholders in examples and redact secret scans.
- Use Alembic for SQLite schema changes. Enable foreign keys and use transactions for related writes.
- Keep the current milestone small. Review actual sanitized workbooks before specifying the importer. Add tests for behavior changes and update the setup docs when commands change.
- Keep Job Search as CareerLift's entry point and personal workspaces reachable at `/home`. Port existing career workflows to the local backend in small steps. Preserve their source and user data during the migration.
- Preserve legacy history. Do not delete remote resources, rewrite Git history, or transmit personal data to external services without explicit approval.
