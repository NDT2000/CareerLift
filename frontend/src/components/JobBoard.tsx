import { useEffect, useState } from "react";
import { Alert, Box, Button, CircularProgress, Paper, Stack, Typography } from "@mui/material";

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
    <>
      <Typography variant="h4" component="h1" sx={{ mb: 3 }}>Job board</Typography>
      {!jobs && !loadError && <CircularProgress size={24} aria-label="Loading jobs" />}
      {loadError && (
        <Alert severity="error">
          The local database is unavailable. Check the setup instructions and reload this page.
        </Alert>
      )}
      {jobs && (
        <Paper variant="outlined" sx={{ py: 7, px: 3, textAlign: "center" }}>
          <Typography component="h2" variant="h6">Job Search sync</Typography>
          <Button sx={{ mt: 2 }} variant="contained" onClick={syncNow} disabled={syncing}>
            {syncing ? "Syncing…" : "Sync now"}
          </Button>
          {syncError && <Alert sx={{ mt: 2 }} severity="error">{syncError}</Alert>}
          {report && (
            <Box role="status" sx={{ mt: 2, textAlign: "left" }}>
              {Object.entries(report).map(([tab, result]) => (
                <Box component="section" key={tab} sx={{ mb: 2 }}>
                  <Typography component="h3" sx={{ fontWeight: 700 }}>{tab}</Typography>
                  <Typography>
                    {result.added} added, {result.matched} matched, {result.errors.length} rejected
                  </Typography>
                  {result.errors.length > 0 && (
                    <details>
                      <summary>Rejected rows</summary>
                      <ul>
                        {result.errors.map(({ row, error }) => (
                          <li key={row}>Row {row}: {error}</li>
                        ))}
                      </ul>
                    </details>
                  )}
                </Box>
              ))}
            </Box>
          )}
        </Paper>
      )}
      {jobs && (
        <Stack component="section" aria-labelledby="saved-jobs" spacing={2} sx={{ mt: 4 }}>
          <Typography variant="h6" component="h2" id="saved-jobs">Saved jobs</Typography>
          {!jobs.length && <Typography color="text.secondary">No jobs yet.</Typography>}
          {jobs.map((job) => (
            <Paper key={job.id} variant="outlined" sx={{ p: 2 }}>
              <Typography component="h3" variant="subtitle1" sx={{ fontWeight: 700 }}>
                {job.title}
              </Typography>
              <Typography>{[job.company, job.location].filter(Boolean).join(" · ")}</Typography>
              <Typography color="text.secondary">
                {job.status} · {job.sources.join(", ")}
              </Typography>
              {job.apply_url && (
                <Button href={job.apply_url} target="_blank" rel="noopener noreferrer">
                  Open posting
                </Button>
              )}
            </Paper>
          ))}
        </Stack>
      )}
    </>
  );
}
