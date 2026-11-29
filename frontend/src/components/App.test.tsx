import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  window.history.replaceState(null, "", "/");
});

test("opens the job board when the local database is ready", async () => {
  window.history.replaceState(null, "", "/jobs");
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => [],
  });
  render(<App />);

  expect(screen.getByRole("heading", { name: "Job board" })).toBeInTheDocument();
  expect(await screen.findByRole("heading", { name: "Job Search sync" })).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/jobs", expect.any(Object));
});

test("reports an unavailable database", async () => {
  window.history.replaceState(null, "", "/jobs");
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: false });
  render(<App />);

  expect(await screen.findByRole("alert")).toHaveTextContent("The local database is unavailable");
});

test("syncs both tabs and shows the import report", async () => {
  window.history.replaceState(null, "", "/jobs");
  globalThis.fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => [] })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        "Claude daily job search": { added: 1, matched: 0, errors: [] },
        "ChatGPT daily job search": {
          added: 0, matched: 1, errors: [{ row: 3, error: "Invalid row" }],
        },
      }),
    })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => [{
        id: 1, title: "Software Engineer", company: "Example", location: "Toronto",
        status: "New", apply_url: "https://jobs.example/1", sources: ["Claude", "ChatGPT"],
      }],
    });
  render(<App />);

  fireEvent.click(await screen.findByRole("button", { name: "Sync now" }));
  expect(await screen.findByRole("status")).toHaveTextContent("1 added, 0 matched, 0 rejected");
  expect(screen.getByRole("status")).toHaveTextContent("0 added, 1 matched, 1 rejected");
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/google-sheets/sync", { method: "POST" });
  expect(await screen.findByRole("heading", { name: "Software Engineer" })).toBeInTheDocument();
});

test("opens the workspace home and creates a workspace", async () => {
  globalThis.fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => [] })
    .mockResolvedValueOnce({
      ok: true, json: async () => ({ id: 1, name: "Backend roles", description: "" }),
    });
  render(<App />);
  expect(screen.getByRole("heading", { name: "Your workspaces" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Job board" })).toHaveAttribute("href", "/jobs");
  fireEvent.change(await screen.findByRole("textbox", { name: /workspace name/i }), {
    target: { value: "Backend roles" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create workspace" }));
  expect(await screen.findByRole("heading", { name: "Backend roles" })).toBeInTheDocument();
});
