import { useEffect, useState } from "react";
import { Alert, Box, CircularProgress, Container, CssBaseline, Paper, Typography } from "@mui/material";

type BoardState = "loading" | "ready" | "unavailable";

export default function App() {
  const [state, setState] = useState<BoardState>("loading");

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
          <Typography variant="h6" component="p" fontWeight={700}>CareerLift</Typography>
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
            <Typography component="h2" variant="h6">No jobs yet</Typography>
          </Paper>
        )}
      </Container>
    </>
  );
}
