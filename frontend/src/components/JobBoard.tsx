import { useEffect, useState } from "react";
import { Alert, CircularProgress } from "@mui/material";
import "./job-board.css";

type TabReport = {
  added: number;
  matched: number;
  errors: { row: number; error: string }[];
};

type Job = {
  id: number;
  title: string;
  company: string;
  location: string;
  status: string;
  apply_url: string | null;
  sources: string[];
};

async function loadJobs(signal?: AbortSignal): Promise<Job[]> {
  const response = await fetch("/api/jobs", { signal });
  if (!response.ok) throw new Error("The local database is unavailable.");
  return response.json();
}

export default function JobBoard() {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [loadError, setLoadError] = useState(false);

  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState("");
  const [report, setReport] = useState<Record<string, TabReport> | null>(null);

  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("newest");
  const query = search.trim().toLowerCase();
  const visibleJobs = (jobs ?? []).filter((job) =>
    [job.title, job.company, job.location].some((field) => field.toLowerCase().includes(query))
    && (!source || job.sources.includes(source))
    && (!status || job.status === status),
  );
  if (sort === "title") visibleJobs.sort((a, b) => a.title.localeCompare(b.title));
  const sourceOptions = [...new Set(jobs?.flatMap((job) => job.sources) ?? [])].sort();
  const statusOptions = [...new Set(jobs?.map((job) => job.status) ?? [])].sort();

  async function syncNow() {
    setSyncing(true);
    setSyncError("");
    setReport(null);
    try {
      const response = await fetch("/api/google-sheets/sync", { method: "POST" });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail ?? "Google Sheets sync failed.");
      }
      setReport(result);
      setJobs(await loadJobs());
    } catch (error) {
      setSyncError(error instanceof Error ? error.message : "Google Sheets sync failed.");
    } finally {
      setSyncing(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();

    loadJobs(controller.signal).then(
      (items) => { if (!controller.signal.aborted) setJobs(items); },
      () => { if (!controller.signal.aborted) setLoadError(true); },
    );
    return () => controller.abort();
  }, []);

  return (
    <div className="job-board">
      <section className="board-hero" aria-labelledby="board-title">
        <div>
          <h1 id="board-title">Job board</h1>
          <p>Find and review the opportunities saved in your Job Search sheets.</p>
        </div>
        {jobs && (
          <section className="board-sync" aria-labelledby="sync-title">
            <div>
              <h2 id="sync-title">Job Search sync</h2>
              <span>Google Sheets · Read-only</span>
            </div>
            <button type="button" onClick={syncNow} disabled={syncing} className="board-sync-button">
              <span aria-hidden="true" className={syncing ? "board-syncing" : ""}>↻</span>
              {syncing ? "Syncing…" : "Sync now"}
            </button>
          </section>
        )}
      </section>

      {syncError && <Alert severity="error">{syncError}</Alert>}
      {report && (
        <div className="board-sync-results" role="status">
          {Object.entries(report).map(([tab, result]) => (
            <section key={tab}>
              <h3>{tab}</h3>
              <p>{result.added} added, {result.matched} matched, {result.errors.length} rejected</p>
              {result.errors.length > 0 && (
                <details>
                  <summary>Rejected rows</summary>
                  <ul>{result.errors.map(({ row, error }) => <li key={row}>Row {row}: {error}</li>)}</ul>
                </details>
              )}
            </section>
          ))}
        </div>
      )}

      {!jobs && !loadError && <CircularProgress size={24} aria-label="Loading jobs" />}
      {loadError && (
        <Alert severity="error">
          The local database is unavailable. Check the setup instructions and reload this page.
        </Alert>
      )}

      {jobs && (
        <>
          <dl className="board-stats">
            <div><dt>Saved jobs</dt><dd>{jobs.length}</dd></div>
            <div><dt>Companies</dt><dd>{new Set(jobs.map((job) => job.company.toLowerCase())).size}</dd></div>
            <div><dt>Found by both sources</dt><dd>{jobs.filter((job) => job.sources.length > 1).length}</dd></div>
          </dl>

          <section className="board-results" aria-labelledby="saved-jobs">
            <div className="board-section-title">
              <h2 id="saved-jobs">Saved opportunities</h2>
              <span aria-live="polite">{visibleJobs.length} of {jobs.length} jobs</span>
            </div>
            <div className="board-controls">
              <label className="board-search">
                <span>Search</span>
                <input type="search" placeholder="Role, company, or location" value={search}
                  onChange={(event) => setSearch(event.target.value)} />
              </label>
              <label>
                <span>Source</span>
                <select value={source} onChange={(event) => setSource(event.target.value)}>
                  <option value="">All sources</option>
                  {sourceOptions.map((option) => <option key={option}>{option}</option>)}
                </select>
              </label>
              <label>
                <span>Status</span>
                <select value={status} onChange={(event) => setStatus(event.target.value)}>
                  <option value="">All statuses</option>
                  {statusOptions.map((option) => <option key={option}>{option}</option>)}
                </select>
              </label>
              <label>
                <span>Sort by</span>
                <select value={sort} onChange={(event) => setSort(event.target.value)}>
                  <option value="newest">Recently added</option>
                  <option value="title">Role A–Z</option>
                </select>
              </label>
            </div>

            {visibleJobs.length > 0 ? (
              <div className="board-table-scroll" role="region" aria-label="Job listings" tabIndex={0}>
                <table className="board-table" aria-labelledby="saved-jobs">
                  <thead>
                    <tr>
                      <th scope="col">Opportunity</th><th scope="col">Location</th>
                      <th scope="col">Source</th><th scope="col">Status</th><th scope="col">Posting</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleJobs.map((job) => (
                      <tr key={job.id}>
                        <th scope="row"><h3>{job.title}</h3><span>{job.company}</span></th>
                        <td>{job.location || "—"}</td>
                        <td>
                          <div className="board-tags">
                            {job.sources.map((item) => (
                              <span key={item} className="board-tag" data-source={item}>{item}</span>
                            ))}
                          </div>
                        </td>
                        <td><span className="board-tag board-status">{job.status}</span></td>
                        <td>{job.apply_url ? (
                          <a className="board-posting" href={job.apply_url} target="_blank"
                            rel="noopener noreferrer" aria-label={`Open posting for ${job.title}`}>
                            Open <span aria-hidden="true">↗</span>
                          </a>
                        ) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="board-empty">
                <h3>{jobs.length ? "No matching jobs" : "No jobs yet"}</h3>
                <p>{jobs.length
                  ? "Try a different search or clear your filters."
                  : "Connect Job Search and use Sync now to import your first listings."}</p>
                {jobs.length > 0 && (
                  <button type="button" onClick={() => { setSearch(""); setSource(""); setStatus(""); }}>
                    Clear filters
                  </button>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
