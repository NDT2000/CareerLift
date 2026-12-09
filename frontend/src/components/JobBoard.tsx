import { useEffect, useState } from "react";
import { Alert, CircularProgress } from "@mui/material";
import DashboardCharts from "./DashboardCharts";
import JobDetails from "./JobDetails";
import MatchReviews, { type MatchReview } from "./MatchReviews";
import {
  applicationStatuses, countryOf, deadlineFor, shortDate, statusLabel, summarizeJobs,
  type Application, type Job,
} from "./application";
import "./job-board.css";

type TabReport = {
  added: number;
  matched: number;
  review?: number;
  errors: { row: number; error: string }[];
};

type ScanReport = TabReport & { incomplete_boards: number };
type PushReport = { updated: number; missing: number; error: string | null };
type SheetsReport = Record<string, TabReport> & { push?: PushReport; last_sync?: string };

function tabReports(report: SheetsReport) {
  return Object.entries(report).filter(([key]) => key !== "push" && key !== "last_sync") as [string, TabReport][];
}

function syncTime(value: string) {
  return new Date(value).toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  });
}
type DiscoverySource = "sheets" | "career-ops";

async function loadBoard(signal?: AbortSignal): Promise<{ jobs: Job[]; reviews: MatchReview[] }> {
  const [jobs, reviews] = await Promise.all([
    fetch("/api/jobs", { signal }),
    fetch("/api/job-matches", { signal }),
  ]);
  if (!jobs.ok || !reviews.ok) throw new Error("The local database is unavailable.");
  return { jobs: await jobs.json(), reviews: await reviews.json() };
}

function ImportReport({ report, rowLabel }: { report: TabReport; rowLabel: string }) {
  return (
    <>
      <p>
        {report.added} added, {report.matched} matched, {report.errors.length} rejected
        {report.review ? `, ${report.review} to review` : ""}
      </p>
      {report.errors.length > 0 && (
        <details>
          <summary>Rejected rows</summary>
          <ul>{report.errors.map(({ row, error }) => (
            <li key={row}>{rowLabel} {row}: {error}</li>
          ))}</ul>
        </details>
      )}
    </>
  );
}

export default function JobBoard() {
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [reviews, setReviews] = useState<MatchReview[]>([]);
  const [loadError, setLoadError] = useState(false);

  const [discovering, setDiscovering] = useState<DiscoverySource | null>(null);
  const [resolving, setResolving] = useState(false);
  const [actionError, setActionError] = useState("");
  const [sheetsReport, setSheetsReport] = useState<SheetsReport | null>(null);
  const [lastSync, setLastSync] = useState<string | null>(null);
  const [scanReport, setScanReport] = useState<ScanReport | null>(null);
  const busy = discovering !== null || resolving;

  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [country, setCountry] = useState("");
  const [sort, setSort] = useState("newest");
  const [selected, setSelected] = useState<Job | null>(null);
  const [saved, setSaved] = useState("");
  const [showAllReady, setShowAllReady] = useState(false);
  const overview = summarizeJobs(jobs ?? []);
  const nextJobs = showAllReady ? overview.upNext : overview.upNext.slice(0, 5);

  function saveApplication(application: Application) {
    setJobs((items) => items?.map((job) => job.id === selected?.id ? {
      ...job,
      status: application.status,
      submitted_on: application.submitted_on,
      application_deadline: application.application_deadline,
    } : job) ?? null);
    setSelected(null);
    setSaved(application.sheet_message ?? "Application saved.");
  }
  const query = search.trim().toLowerCase();
  const visibleJobs = (jobs ?? []).filter((job) =>
    [job.title, job.company, job.location].some((field) => field.toLowerCase().includes(query))
    && (!source || job.sources.includes(source))
    && (!status || job.status === status)
    && (!country || countryOf(job) === country),
  );
  const filtered = Boolean(query || source || status || country);
  function clearFilters() {
    setSearch(""); setSource(""); setStatus(""); setCountry("");
  }
  if (sort === "title") visibleJobs.sort((a, b) => a.title.localeCompare(b.title));
  const sourceOptions = [...new Set(jobs?.flatMap((job) => job.sources) ?? [])].sort();
  const countryOptions = [...new Set(jobs?.map(countryOf) ?? [])].sort();
  const statusOptions = [...new Set([...applicationStatuses, ...(jobs?.map((job) => job.status) ?? [])])];

  const overlaps = jobs?.filter((job) =>
    job.sources.includes("Career Ops") && job.sources.some((item) => item === "Claude" || item === "ChatGPT"),
  ).length ?? 0;

  async function refreshBoard() {
    const board = await loadBoard();
    setJobs(board.jobs);
    setReviews(board.reviews);
  }

  async function discover(provider: DiscoverySource) {
    const sheets = provider === "sheets";
    setDiscovering(provider);
    setActionError("");
    if (sheets) setSheetsReport(null);
    else setScanReport(null);
    try {
      const path = sheets ? "/api/google-sheets/sync" : "/api/career-ops/scan";
      const response = await fetch(path, { method: "POST" });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.detail ?? (sheets ? "Google Sheets sync failed." : "Career Ops scan failed."));
      }
      if (sheets) {
        setSheetsReport(result);
        if (result.last_sync) setLastSync(result.last_sync);
      } else setScanReport(result);
      await refreshBoard();
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not load discoveries.");
    } finally {
      setDiscovering(null);
    }
  }

  async function resolveMatch(reviewId: number, jobId: number | null) {
    setResolving(true);
    setActionError("");
    setSaved("");
    try {
      const response = await fetch(`/api/job-matches/${reviewId}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_id: jobId }),
      });
      if (!response.ok) {
        const result = await response.json();
        throw new Error(result.detail ?? "Could not save the match decision.");
      }
      setReviews((items) => items.filter((review) => review.id !== reviewId));
      setSaved(jobId === null ? "Saved as a separate job." : "Linked to the existing job.");
      await refreshBoard();
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not save the match decision.");
    } finally {
      setResolving(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();

    loadBoard(controller.signal).then(
      (board) => {
        if (!controller.signal.aborted) {
          setJobs(board.jobs);
          setReviews(board.reviews);
        }
      },
      () => { if (!controller.signal.aborted) setLoadError(true); },
    );

    // Pull the sheet once a day, on the first visit after the configured time.
    async function dailySync() {
      try {
        const response = await fetch("/api/google-sheets/daily-sync", { method: "POST", signal: controller.signal });
        const result = await response.json();
        if (controller.signal.aborted) return;
        if (!response.ok) {
          setActionError(`Daily Google Sheets sync failed: ${result.detail ?? "try Sync Sheets."}`);
          return;
        }
        if (result.last_sync) setLastSync(result.last_sync);
        if (result.ran) {
          const { ran: _ran, ...report } = result;
          setSheetsReport(report);
          const board = await loadBoard(controller.signal);
          if (!controller.signal.aborted) {
            setJobs(board.jobs);
            setReviews(board.reviews);
          }
        }
      } catch {
        // The board still works offline; the manual Sync Sheets button reports errors.
      }
    }
    void dailySync();
    return () => controller.abort();
  }, []);

  return (
    <div className="job-board">
      <section className="board-hero" aria-labelledby="board-title">
        <div>
          <h1 id="board-title">Job Search</h1>
          <p>Review openings and keep your applications moving.</p>
        </div>
        {jobs && (
          <div className="board-discovery">
            <section className="board-sync" aria-labelledby="sync-title">
              <div>
                <h2 id="sync-title">Job Search sync</h2>
                <span>
                  Google Sheets · Two-way{lastSync ? ` · Last synced ${syncTime(lastSync)}` : ""}
                </span>
              </div>
              <button type="button" onClick={() => discover("sheets")} disabled={busy} className="board-sync-button">
                <span aria-hidden="true" className={discovering === "sheets" ? "board-syncing" : ""}>↻</span>
                {discovering === "sheets" ? "Syncing…" : "Sync Sheets"}
              </button>
            </section>
            <section className="board-sync" aria-labelledby="career-ops-title">
              <div>
                <h2 id="career-ops-title">Career Ops</h2>
                <a href="https://github.com/career-ops-hq/career-ops" target="_blank"
                  rel="noopener noreferrer">By @santifer and contributors</a>
              </div>
              <button type="button" onClick={() => discover("career-ops")} disabled={busy} className="board-sync-button">
                {discovering === "career-ops" ? "Scanning…" : "Scan with Career Ops"}
              </button>
            </section>
          </div>
        )}
      </section>

      {actionError && <Alert severity="error">{actionError}</Alert>}
      {(sheetsReport || scanReport) && (
        <div className="board-sync-results" role="status">
          {sheetsReport && tabReports(sheetsReport).map(([tab, result]) => (
            <section key={tab}>
              <h3>{tab}</h3>
              <ImportReport report={result} rowLabel="Row" />
            </section>
          ))}
          {sheetsReport?.push && (
            <section>
              <h3>Updates sent to the sheet</h3>
              <p>{sheetsReport.push.error ?? `${sheetsReport.push.updated} jobs updated`
                + (sheetsReport.push.missing ? `, ${sheetsReport.push.missing} rows no longer in the sheet` : "")}</p>
            </section>
          )}
          {scanReport && (
            <section>
              <h3>Career Ops scan</h3>
              <ImportReport report={scanReport} rowLabel="History row" />
              {scanReport.incomplete_boards > 0 && (
                <p>{scanReport.incomplete_boards} boards failed or returned incomplete results.</p>
              )}
            </section>
          )}
        </div>
      )}

      {saved && <Alert severity="success" onClose={() => setSaved("")}>{saved}</Alert>}

      {!jobs && !loadError && <CircularProgress size={24} aria-label="Loading jobs" />}
      {loadError && (
        <Alert severity="error">
          The local database is unavailable. Check the setup instructions and reload this page.
        </Alert>
      )}

      {jobs && (
        <>
          <section className="board-overview" aria-labelledby="overview-title">
            <h2 id="overview-title">Application overview</h2>
            <dl className="board-stats">
              <div><dt>Submitted this week</dt><dd>{overview.submitted}</dd></div>
              <div><dt>Applications in progress</dt><dd>{overview.active}</dd></div>
              <div><dt>Deadlines in the next 7 days</dt><dd>{overview.dueSoon}</dd></div>
            </dl>
          </section>

          <section className="board-filters" aria-labelledby="filters-title">
            <div className="board-section-title">
              <h2 id="filters-title">Filters</h2>
              {filtered && (
                <button type="button" className="board-job-title" onClick={clearFilters}>Reset filters</button>
              )}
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
                  {statusOptions.map((option) => <option value={option} key={option}>{statusLabel(option)}</option>)}
                </select>
              </label>
              <label>
                <span>Country</span>
                <select value={country} onChange={(event) => setCountry(event.target.value)}>
                  <option value="">All countries</option>
                  {countryOptions.map((option) => <option key={option}>{option}</option>)}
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
            <p className="board-filter-note">Charts and the job board show the jobs that match these filters.</p>
          </section>

          <DashboardCharts jobs={visibleJobs} />

          <section className="board-results board-queue" aria-labelledby="up-next">
            <div className="board-section-title">
              <h2 id="up-next">Up next</h2>
              {overview.upNext.length > 0 && <span>{overview.upNext.length} ready to apply</span>}
            </div>
            {overview.upNext.length ? (
              <ul id="ready-jobs">
                {nextJobs.map(({ job, deadline }) => (
                  <li key={job.id}>
                    <div>
                      <button className="board-job-title" type="button" disabled={busy}
                        onClick={() => setSelected(job)}>{job.title}</button>
                      <span className="board-queue-company">{job.company}</span>
                    </div>
                    <span className="board-queue-date">
                      {deadline ? `Due ${shortDate(deadline)}` : "No deadline"}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p>Set a job to Ready to apply to add it here.</p>
            )}
            {overview.upNext.length > 5 && (
              <button className="board-job-title board-queue-toggle" type="button"
                aria-expanded={showAllReady} aria-controls="ready-jobs"
                onClick={() => setShowAllReady((open) => !open)}>
                {showAllReady ? "Show fewer jobs" : `Show all ${overview.upNext.length} ready jobs`}
              </button>
            )}
          </section>

          <MatchReviews reviews={reviews} disabled={busy} onResolve={resolveMatch} />

          <section className="board-results" aria-labelledby="saved-jobs">
            <div className="board-section-title">
              <h2 id="saved-jobs">Job board</h2>
              <span aria-live="polite">
                {visibleJobs.length} of {jobs.length} jobs · {overlaps} found by Sheets and Career Ops
              </span>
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
                    {visibleJobs.map((job) => {
                      const deadline = deadlineFor(job);
                      return (
                        <tr key={job.id}>
                          <th scope="row">
                            <h3><button className="board-job-title" type="button" disabled={busy}
                              onClick={() => setSelected(job)}>{job.title}</button></h3>
                            <span>{job.company}</span>
                          </th>
                          <td>{job.location || "—"}</td>
                          <td>
                            <div className="board-tags">
                              {job.sources.map((item) => (
                                <span key={item} className="board-tag" data-source={item}>{item}</span>
                              ))}
                            </div>
                          </td>
                          <td>
                            <span className="board-tag board-status">{statusLabel(job.status)}</span>
                            {deadline && (
                              <div className="board-table-deadline">Due {shortDate(deadline)}</div>
                            )}
                          </td>
                          <td>{job.apply_url ? (
                            <a className="board-posting" href={job.apply_url} target="_blank"
                              rel="noopener noreferrer" aria-label={`Open posting for ${job.title}`}>
                              Open <span aria-hidden="true">↗</span>
                            </a>
                          ) : "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="board-empty">
                <h3>{jobs.length ? "No matching jobs" : "No jobs yet"}</h3>
                <p>{jobs.length
                  ? "Try a different search or clear your filters."
                  : "Sync your Google Sheet or scan with Career Ops to import your first listings."}</p>
                {jobs.length > 0 && (
                  <button type="button" onClick={clearFilters}>
                    Clear filters
                  </button>
                )}
              </div>
            )}
          </section>
        </>
      )}
      {selected && (
        <JobDetails key={selected.id} job={selected} onClose={() => setSelected(null)}
          onSaved={saveApplication} />
      )}
    </div>
  );
}
