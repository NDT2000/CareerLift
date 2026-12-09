export const applicationStatuses = [
  "New", "Shortlisted", "Resume Ready", "Applied", "Interviewing", "Rejected", "Offer", "Archived",
] as const;

export type ApplicationStatus = typeof applicationStatuses[number];

type Tracking = {
  status: string;
  submitted_on: string | null;
  application_deadline: string | null;
};

export type Job = Tracking & {
  id: number;
  title: string;
  company: string;
  location: string;
  country?: string;
  apply_url: string | null;
  sources: string[];
  sheet_deadline: string | null;
  source_deadline?: string | null;
};

export type Application = Tracking & {
  notes: string;
  referral_name?: string;
  sheet_push_pending?: boolean;
  sheet_message?: string;
  history: { id: number; previous_status: string; status: string; changed_at: string }[];
};

const pending = new Set(["New", "Shortlisted", "Resume Ready"]);
const inProgress = new Set(["Applied", "Interviewing", "Offer"]);

export function statusLabel(status: string) {
  return status === "Resume Ready" ? "Ready to apply" : status;
}

export function localDate(date = new Date()) {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

export function deadlineFor(job: Job) {
  return job.application_deadline ?? job.source_deadline ?? job.sheet_deadline;
}

export function shortDate(date: string) {
  return new Date(`${date}T00:00:00`).toLocaleDateString(undefined, {
    month: "short", day: "numeric", year: "numeric",
  });
}

export function summarizeJobs(jobs: Job[], now = new Date()) {
  const today = localDate(now);
  const monday = localDate(new Date(
    now.getFullYear(), now.getMonth(), now.getDate() - (now.getDay() + 6) % 7,
  ));
  const endOfWindow = localDate(new Date(
    now.getFullYear(), now.getMonth(), now.getDate() + 7,
  ));
  const datedJobs = jobs.map((job) => ({ job, deadline: deadlineFor(job) }));
  return {
    submitted: jobs.filter((job) =>
      job.submitted_on && job.submitted_on >= monday && job.submitted_on <= today,
    ).length,
    active: jobs.filter((job) => inProgress.has(job.status)).length,
    dueSoon: datedJobs.filter(({ job, deadline }) =>
      pending.has(job.status) && deadline && deadline >= today && deadline < endOfWindow,
    ).length,
    upNext: datedJobs
      .filter(({ job, deadline }) => job.status === "Resume Ready" && (!deadline || deadline >= today))
      .sort((a, b) => {
        const left = a.deadline ?? "9999-99-99";
        const right = b.deadline ?? "9999-99-99";
        return left.localeCompare(right) || b.job.id - a.job.id;
      }),
  };
}

export const noCountry = "Not specified";

export function countryOf(job: Job) {
  return job.country?.trim() || noCountry;
}

export type ChartBar = { label: string; value: number };

function mondayOf(date: Date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() - (date.getDay() + 6) % 7);
}

export function chartData(jobs: Job[], now = new Date(), weeks = 8, topCountries = 6) {
  const statuses: string[] = [...applicationStatuses];
  for (const job of jobs) if (!statuses.includes(job.status)) statuses.push(job.status);
  const byStatus = statuses
    .map((status) => ({ label: statusLabel(status), value: jobs.filter((job) => job.status === status).length }))
    .filter((bar, index) => bar.value > 0 || index < applicationStatuses.length);

  const thisMonday = mondayOf(now);
  const weekly: ChartBar[] = [];
  for (let offset = weeks - 1; offset >= 0; offset -= 1) {
    const start = new Date(thisMonday.getFullYear(), thisMonday.getMonth(), thisMonday.getDate() - offset * 7);
    const end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
    const [from, to] = [localDate(start), localDate(end)];
    weekly.push({
      label: start.toLocaleDateString(undefined, { month: "numeric", day: "numeric" }),
      value: jobs.filter((job) => job.submitted_on && job.submitted_on >= from && job.submitted_on <= to).length,
    });
  }

  const counts = new Map<string, number>();
  for (const job of jobs) counts.set(countryOf(job), (counts.get(countryOf(job)) ?? 0) + 1);
  const ranked = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const byCountry = ranked.slice(0, topCountries).map(([label, value]) => ({ label, value }));
  const rest = ranked.slice(topCountries).reduce((sum, [, value]) => sum + value, 0);
  if (rest) byCountry.push({ label: "Other", value: rest });

  return { byStatus, weekly, byCountry };
}
