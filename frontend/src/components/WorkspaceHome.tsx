import { Alert, Button, CircularProgress, Paper, Stack, TextField, Typography } from "@mui/material";
import { useEffect, useState, type FormEvent } from "react";

type Workspace = { id: number; name: string; description: string };

export default function WorkspaceHome() {
  const [workspaces, setWorkspaces] = useState<Workspace[] | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      try {
        const response = await fetch("/api/workspaces", { signal: controller.signal });
        if (!response.ok) throw new Error();
        const items = await response.json();
        if (!controller.signal.aborted) setWorkspaces(items);
      } catch {
        if (!controller.signal.aborted) setError("Could not load your workspaces.");
      }
    }

    void load();
    return () => controller.abort();
  }, []);

  async function addWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const response = await fetch("/api/workspaces", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, description }),
      });
      if (!response.ok) throw new Error();
      const workspace: Workspace = await response.json();
      setWorkspaces((items) => [workspace, ...(items ?? [])]);
      setName("");
      setDescription("");
    } catch {
      setError("Could not create the workspace.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Stack spacing={3}>
      <Typography variant="h4" component="h1">Your workspaces</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {!workspaces && !error && <CircularProgress size={24} aria-label="Loading workspaces" />}
      {workspaces?.map((workspace) => (
        <Paper key={workspace.id} variant="outlined" sx={{ p: 2 }}>
          <Typography variant="h6" component="h2">{workspace.name}</Typography>
          {workspace.description && <Typography>{workspace.description}</Typography>}
        </Paper>
      ))}
      {workspaces && (
        <Paper variant="outlined" sx={{ p: 3 }}>
          <Stack component="form" spacing={2} onSubmit={addWorkspace}>
            <Typography variant="h6" component="h2">Create a workspace</Typography>
            <TextField
              label="Workspace name"
              value={name}
              required
              slotProps={{ htmlInput: { maxLength: 120 } }}
              onChange={(event) => setName(event.target.value)}
            />
            <TextField
              label="Description"
              value={description}
              multiline
              slotProps={{ htmlInput: { maxLength: 2000 } }}
              onChange={(event) => setDescription(event.target.value)}
            />
            <Button type="submit" variant="contained" disabled={saving || !name.trim()}>
              {saving ? "Creating…" : "Create workspace"}
            </Button>
          </Stack>
        </Paper>
      )}
    </Stack>
  );
}
