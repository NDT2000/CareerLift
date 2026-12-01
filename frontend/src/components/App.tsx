import { Box, Button, Container, CssBaseline, Stack, Typography } from "@mui/material";
import JobBoard from "./JobBoard";
import WorkspaceHome from "./WorkspaceHome";

export default function App() {
  const onBoard = window.location.pathname !== "/home";

  return (
    <>
      <CssBaseline />
      <Box component="header" sx={{ borderBottom: 1, borderColor: onBoard ? "#e1e8e5" : "divider", bgcolor: "white" }}>
        <Container maxWidth={onBoard ? "lg" : "md"}>
          <Stack direction="row" sx={{ alignItems: "center", justifyContent: "space-between", py: 2 }}>
            <Typography variant="h6" component="p" sx={{ fontWeight: 700 }}>
              CareerLift
            </Typography>
            <Stack component="nav" aria-label="Main navigation" direction="row" spacing={1}>
              <Button href="/home" aria-current={onBoard ? undefined : "page"}>Workspaces</Button>
              <Button href="/" variant={onBoard ? "contained" : "text"} aria-current={onBoard ? "page" : undefined} sx={onBoard ? { bgcolor: "#163d36", textTransform: "none" } : undefined}>Job Search</Button>
            </Stack>
          </Stack>
        </Container>
      </Box>
      <Box sx={onBoard ? { bgcolor: "#f4f7f5", minHeight: "calc(100vh - 72px)" } : undefined}>
        <Container component="main" maxWidth={onBoard ? "lg" : "md"} sx={{ py: { xs: 3, md: 5 } }}>
          {onBoard ? <JobBoard /> : <WorkspaceHome />}
        </Container>
      </Box>
    </>
  );
}
