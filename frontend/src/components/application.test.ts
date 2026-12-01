import { expect, test } from "vitest";
import { summarizeJobs, type Job } from "./application";

test("uses first submission dates and ranks ready jobs by effective deadline", () => {
  function job(id: number, tracking: Partial<Job>): Job {
    return {
      id, title: "Engineer", company: "Example", location: "", status: "Resume Ready",
      apply_url: null, sources: ["Claude"], submitted_on: null,
      sheet_deadline: null, application_deadline: null, ...tracking,
    };
  }
  const overview = summarizeJobs([
    job(1, { sheet_deadline: "2026-12-03" }),
    job(2, { sheet_deadline: "2026-12-06", application_deadline: "2026-11-30" }),
    job(3, {}),
    job(4, { sheet_deadline: "2026-11-29" }),
    job(5, { status: "Rejected", submitted_on: "2026-11-30" }),
    job(6, { status: "Interviewing", submitted_on: "2026-11-29" }),
    job(7, { status: "New", sheet_deadline: "2026-12-07" }),
  ], new Date(2026, 10, 30));

  expect(overview.submitted).toBe(1);
  expect(overview.active).toBe(1);
  expect(overview.dueSoon).toBe(2);
  expect(overview.upNext.map(({ job }) => job.id)).toEqual([2, 1, 3]);
});
