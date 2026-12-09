import { expect, test } from "vitest";
import { chartData, summarizeJobs, type Job } from "./application";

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

test("counts statuses, weekly submissions, and top countries for the charts", () => {
  const base: Job = {
    id: 0, title: "Engineer", company: "Example", location: "", status: "New",
    apply_url: null, sources: ["Claude"], submitted_on: null,
    sheet_deadline: null, application_deadline: null,
  };
  const jobs: Job[] = [
    { ...base, id: 1, country: "Canada", status: "Applied", submitted_on: "2026-12-07" },
    { ...base, id: 2, country: "Canada", status: "Applied", submitted_on: "2026-12-01" },
    { ...base, id: 3, country: "Germany", status: "Interviewing", submitted_on: "2026-10-01" },
    { ...base, id: 4, country: "", status: "New" },
    ...["A", "B", "C", "D", "E", "F"].map((country, index) => ({ ...base, id: 10 + index, country })),
  ];
  const charts = chartData(jobs, new Date(2026, 11, 8));

  expect(charts.byStatus.find((bar) => bar.label === "Applied")?.value).toBe(2);
  expect(charts.byStatus.find((bar) => bar.label === "Ready to apply")?.value).toBe(0);
  expect(charts.weekly).toHaveLength(8);
  expect(charts.weekly.map((bar) => bar.value).slice(-2)).toEqual([1, 1]);
  expect(charts.weekly.reduce((sum, bar) => sum + bar.value, 0)).toBe(2);
  expect(charts.byCountry[0]).toEqual({ label: "Canada", value: 2 });
  expect(charts.byCountry.at(-1)).toEqual({ label: "Other", value: 3 });
  expect(charts.byCountry).toHaveLength(7);
});
