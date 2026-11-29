import { useEffect, useState } from "react";
import { Alert, Box, Button, CircularProgress, Container, CssBaseline, Paper, Typography } from "@mui/material";

type TabReport = {
  added: number;
  matched: number;
  errors: { row: number; error: string }[];
};

type BoardState = "loading" | "ready" | "unavailable";

export default function App() {
  const [state, setState] = useState<BoardState>("loading");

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
    } catch (error) {
      setSyncError(error instanceof Error ? error.message : "Google Sheets sync failed.");
    } finally {
      setSyncing(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();

    async function checkDatabase() {
      try {
        const response = await fetch("/api/health", { signal: controller.signal });
        if (!response.ok || (await response.json()).status !== "ok") {
          throw new Error("Database unavailable");
        }
        if (!controller.signal.aborted) setState("ready");
      } catch {
        if (!controller.signal.aborted) setState("unavailable");
      }
    }

    void checkDatabase();
    return () => controller.abort();
  }, []);

  return (
    <>
      <CssBaseline />
      <Box component="header" sx={{ borderBottom: 1, borderColor: "divider", py: 2 }}>
        <Container maxWidth="md">
          <Typography variant="h6" component="p" sx={{ fontWeight: 700 }}>CareerLift</Typography>
        </Container>
      </Box>
      <Container component="main" maxWidth="md" sx={{ py: { xs: 4, md: 7 } }}>
        <Typography variant="h4" component="h1" sx={{ mb: 3 }}>Job board</Typography>
        {state === "loading" && <CircularProgress size={24} aria-label="Checking local database" />}
        {state === "unavailable" && (
          <Alert severity="error">
            The local database is unavailable. Check the setup instructions and reload this page.
          </Alert>
        )}
        {state === "ready" && (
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
      </Container>
    </>
  );
}
