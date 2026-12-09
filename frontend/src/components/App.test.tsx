import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import App from "./App";
import { localDate } from "./application";

const originalFetch = globalThis.fetch;

function mockEmptyMatchReviews() {
  const mockedFetch = globalThis.fetch;
  globalThis.fetch = vi.fn((request, init) => {
    if (request === "/api/job-matches") {
      return Promise.resolve({ ok: true, json: async () => [] } as Response);
    }
    if (request === "/api/google-sheets/daily-sync") {
      return Promise.resolve({ ok: true, json: async () => ({ ran: false, last_sync: null }) } as Response);
    }
    return mockedFetch(request, init);
  });
}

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
  mockEmptyMatchReviews();
  render(<App />);

  expect(screen.getByRole("heading", { name: "Job Search" })).toBeInTheDocument();
  expect(await screen.findByRole("heading", { name: "Job Search sync" })).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/jobs", expect.any(Object));
});

test("reports an unavailable database", async () => {
  window.history.replaceState(null, "", "/jobs");
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: false });
  mockEmptyMatchReviews();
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
  mockEmptyMatchReviews();
  render(<App />);

  fireEvent.click(await screen.findByRole("button", { name: "Sync Sheets" }));
  expect(await screen.findByRole("status")).toHaveTextContent("1 added, 0 matched, 0 rejected");
  expect(screen.getByRole("status")).toHaveTextContent("0 added, 1 matched, 1 rejected");
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/google-sheets/sync", { method: "POST" });
  expect(await screen.findByRole("heading", { name: "Software Engineer" })).toBeInTheDocument();
});

test("opens the workspace home and creates a workspace", async () => {
  window.history.replaceState(null, "", "/home");
  globalThis.fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => [] })
    .mockResolvedValueOnce({
      ok: true, json: async () => ({ id: 1, name: "Backend roles", description: "" }),
    });
  mockEmptyMatchReviews();
  render(<App />);
  expect(screen.getByRole("heading", { name: "Your workspaces" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Job Search" })).toHaveAttribute("href", "/");
  fireEvent.change(await screen.findByRole("textbox", { name: /workspace name/i }), {
    target: { value: "Backend roles" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create workspace" }));
  expect(await screen.findByRole("heading", { name: "Backend roles" })).toBeInTheDocument();
});

test("finds jobs by location and filters by source", async () => {
  window.history.replaceState(null, "", "/jobs");
  globalThis.fetch = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => [
      {
        id: 2, title: "Software Engineer", company: "Example", location: "Toronto",
        status: "New", apply_url: "https://jobs.example/2", sources: ["Claude"], country: "Canada",
      },
      {
        id: 1, title: "Data Engineer", company: "Example Labs", location: "Toronto",
        status: "Applied", apply_url: null, sources: ["ChatGPT"], country: "Canada",
      },
      {
        id: 3, title: "Cloud Engineer", company: "Example GmbH", location: "Berlin, Germany",
        status: "New", apply_url: null, sources: ["Claude"], country: "Germany",
      },
    ],
  });
  mockEmptyMatchReviews();
  render(<App />);
  await screen.findByRole("table");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search" }), {
    target: { value: "Toronto" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Source" }), {
    target: { value: "Claude" },
  });
  expect(screen.getByRole("heading", { name: "Software Engineer" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Data Engineer" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open posting for Software Engineer" }))
    .toHaveAttribute("href", "https://jobs.example/2");
  fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
    target: { value: "Applied" },
  });
  expect(screen.getByRole("heading", { name: "No matching jobs" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByRole("heading", { name: "Data Engineer" })).toBeInTheDocument();
  fireEvent.change(screen.getByRole("combobox", { name: "Country" }), {
    target: { value: "Germany" },
  });
  expect(screen.getByRole("heading", { name: "Cloud Engineer" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Data Engineer" })).not.toBeInTheDocument();
  expect(screen.getByRole("figure", { name: "Jobs by country" })).toHaveTextContent("Germany1");
  fireEvent.click(screen.getByRole("button", { name: "Reset filters" }));
  expect(screen.getByRole("heading", { name: "Data Engineer" })).toBeInTheDocument();
});

test("marks an Up next job Applied and updates the overview", async () => {
  const today = localDate();
  const job = {
    id: 7, title: "Platform Engineer", company: "Example", location: "Remote",
    status: "Resume Ready", apply_url: "https://jobs.example/7", sources: ["Claude"],
    submitted_on: null, sheet_deadline: today, application_deadline: null,
  };
  const tracking = {
    status: "Resume Ready", notes: "", submitted_on: null, application_deadline: null, history: [],
  };
  globalThis.fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => [job] })
    .mockResolvedValueOnce({ ok: true, json: async () => tracking })
    .mockResolvedValueOnce({
      ok: true,
      json: async () => ({ ...tracking, status: "Applied", notes: "Sent", submitted_on: today }),
    });
  mockEmptyMatchReviews();
  render(<App />);

  const queue = await screen.findByRole("region", { name: "Up next" });
  fireEvent.click(within(queue).getByRole("button", { name: "Platform Engineer" }));
  const panel = await screen.findByRole("dialog", { name: /platform engineer/i });
  fireEvent.change(await within(panel).findByLabelText("Application status"), {
    target: { value: "Applied" },
  });
  expect(within(panel).getByLabelText("Submission date")).toHaveValue(today);
  fireEvent.change(within(panel).getByLabelText("Notes"), { target: { value: "Sent" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Save changes" }));

  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(within(queue).queryByRole("button", { name: "Platform Engineer" })).not.toBeInTheDocument();
  const overview = screen.getByRole("region", { name: "Application overview" });
  expect(within(overview).getByText("Submitted this week").nextElementSibling).toHaveTextContent("1");
  expect(within(overview).getByText("Applications in progress").nextElementSibling).toHaveTextContent("1");
  expect(within(screen.getByRole("table")).getByText("Applied")).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenLastCalledWith("/api/jobs/7/application", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      status: "Applied", notes: "Sent", application_deadline: null, referral_name: "", submitted_on: today,
    }),
  });
});

test("runs Career Ops discovery and links a possible match", async () => {
  const original = {
    id: 7, title: "Platform Engineer", company: "Example", location: "Toronto",
    status: "Applied", apply_url: "https://jobs.example/7", sources: ["Claude"],
    submitted_on: null, sheet_deadline: null, application_deadline: null,
  };
  let phase = "before";
  globalThis.fetch = vi.fn(async (path) => {
    if (path === "/api/career-ops/scan") {
      phase = "review";
      return Response.json({ added: 0, matched: 0, review: 1, errors: [], incomplete_boards: 0 });
    }
    if (path === "/api/job-matches/1/resolve") {
      phase = "resolved";
      return Response.json({ job_id: 7 });
    }
    if (path === "/api/job-matches") {
      const reviews = phase === "review" ? [{
        id: 1, title: "Platform Engineer", company: "Example", location: "Toronto",
        apply_url: "https://other.example/job/7", source: "Career Ops", candidates: [original],
      }] : [];
      return Response.json(reviews);
    }
    return Response.json([
      phase === "resolved" ? { ...original, sources: ["Career Ops", "Claude"] } : original,
    ]);
  });

  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Scan with Career Ops" }));
  const queue = await screen.findByRole("region", { name: "Review matches" });
  expect(within(queue).getByRole("link", { name: "Open incoming posting" }))
    .toHaveAttribute("href", "https://other.example/job/7");
  fireEvent.click(within(queue).getByRole("button", { name: "Link to this job" }));
  await screen.findByText(/1 found by Sheets and Career Ops/);
  expect(screen.queryByRole("region", { name: "Review matches" })).not.toBeInTheDocument();
  expect(within(screen.getByRole("table")).getByText("Applied")).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/career-ops/scan", { method: "POST" });
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/job-matches/1/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ job_id: 7 }),
  });
});
