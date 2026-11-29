import { render, screen } from "@testing-library/react";
import App from "./App";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
});

test("opens the empty job board when the local database is ready", async () => {
  globalThis.fetch = jest.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ status: "ok" }),
  });
  render(<App />);

  expect(screen.getByRole("heading", { name: "Job board" })).toBeInTheDocument();
  expect(await screen.findByRole("heading", { name: "No jobs yet" })).toBeInTheDocument();
  expect(globalThis.fetch).toHaveBeenCalledWith("/api/health", expect.any(Object));
});

test("reports an unavailable database", async () => {
  globalThis.fetch = jest.fn().mockResolvedValue({ ok: false });
  render(<App />);

  expect(await screen.findByRole("alert")).toHaveTextContent("The local database is unavailable");
});
