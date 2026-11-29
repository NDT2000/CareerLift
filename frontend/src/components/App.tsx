import { Box, Button, Container, CssBaseline, Stack, Typography } from "@mui/material";
import JobBoard from "./JobBoard";
import WorkspaceHome from "./WorkspaceHome";

export default function App() {
  const onBoard = window.location.pathname === "/jobs";

  return (
    <>
      <CssBaseline />
      <Box component="header" sx={{ borderBottom: 1, borderColor: "divider" }}>
        <Container maxWidth="md">
          <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between", py: 2 }}>
            <Typography variant="h6" component="p" sx={{ fontWeight: 700 }}>
              CareerLift
            </Typography>
            <Stack component="nav" aria-label="Main navigation" direction="row" spacing={1}>
              <Button href="/" aria-current={onBoard ? undefined : "page"}>Home</Button>
              <Button href="/jobs" aria-current={onBoard ? "page" : undefined}>Job board</Button>
            </Stack>
          </Stack>
        </Container>
      </Box>
      <Container component="main" maxWidth="md" sx={{ py: { xs: 4, md: 7 } }}>
        {onBoard ? <JobBoard /> : <WorkspaceHome />}
      </Container>
    </>
  );
}
