import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("opens the job board when the local database is ready", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ status: "ok" }),
  });
  render(<App />);

  expect(screen.getByRole("heading", { name: "Job board" })).toBeInTheDocument();
  expect(await screen.findByRole("heading", { name: "Job Search sync" })).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/health", expect.any(Object));
});

test("reports an unavailable database", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: false });
  render(<App />);

  expect(await screen.findByRole("alert")).toHaveTextContent("The local database is unavailable");
});

test("syncs both tabs and shows the import report", async () => {
  globalThis.fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ status: "ok" }) })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        "Claude daily job search": { added: 1, matched: 0, errors: [] },
        "ChatGPT daily job search": {
          added: 0, matched: 1, errors: [{ row: 3, error: "Invalid row" }],
        },
      }),
    });
  render(<App />);

  fireEvent.click(await screen.findByRole("button", { name: "Sync now" }));
  expect(await screen.findByRole("status")).toHaveTextContent("1 added, 0 matched, 0 rejected");
  expect(screen.getByRole("status")).toHaveTextContent("0 added, 1 matched, 1 rejected");
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/google-sheets/sync", { method: "POST" });
});
