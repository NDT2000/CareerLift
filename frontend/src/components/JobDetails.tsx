import {
  Alert, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
} from "@mui/material";
import { useEffect, useState, type FormEvent } from "react";
import {
  applicationStatuses, localDate, shortDate, statusLabel, type Application, type Job,
} from "./application";

type Props = {
  job: Job;
  onClose: () => void;
  onSaved: (application: Application) => void;
};

export default function JobDetails({ job, onClose, onSaved }: Props) {
  const [application, setApplication] = useState<Application | null>(null);
  const [status, setStatus] = useState(job.status);
  const [notes, setNotes] = useState("");
  const [referral, setReferral] = useState("");
  const [deadline, setDeadline] = useState(job.application_deadline ?? "");
  const [submittedOn, setSubmittedOn] = useState(localDate);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const sourceDeadline = job.source_deadline ?? job.sheet_deadline;
  const path = `/api/jobs/${job.id}/application`;

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const response = await fetch(path, { signal: controller.signal });
        if (!response.ok) throw new Error();
        const value: Application = await response.json();
        if (controller.signal.aborted) return;
        setApplication(value);
        setStatus(value.status);
        setNotes(value.notes);
        setReferral(value.referral_name ?? "");
        setDeadline(value.application_deadline ?? "");
      } catch {
        if (!controller.signal.aborted) setError("Could not load the application. Try reopening it.");
      }
    }
    void load();
    return () => controller.abort();
  }, [path]);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      const response = await fetch(path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          status, notes, application_deadline: deadline || null, referral_name: referral,
          submitted_on: status === "Applied" && !application?.submitted_on ? submittedOn : null,
        }),
      });
      if (!response.ok) throw new Error();
      onSaved(await response.json());
    } catch {
      setError("Could not save your changes. Try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open onClose={saving ? undefined : onClose} aria-labelledby="application-title"
      slotProps={{ paper: { sx: {
        position: "absolute", top: 0, right: 0, bottom: 0, m: 0,
        width: { xs: "100%", sm: 470 }, maxWidth: "100%", maxHeight: "100%",
        borderRadius: { xs: 0, sm: "1rem 0 0 1rem" },
      } } }}
    >
      <DialogTitle id="application-title">
        <strong>{job.title}</strong>
        <span className="application-subtitle">{[job.company, job.location].filter(Boolean).join(" · ")}</span>
      </DialogTitle>
      <DialogContent dividers>
        <div className="application-links">
          {job.sources.map((source) => <Chip key={source} label={source} size="small" />)}
          {job.apply_url && (
            <a className="board-posting" href={job.apply_url} target="_blank" rel="noopener noreferrer">
              Open posting <span aria-hidden="true">↗</span>
            </a>
          )}
        </div>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {!application && !error && <CircularProgress size={24} aria-label="Loading application" />}
        {application && (
          <form id="application-form" className="application-form" onSubmit={save}>
            <fieldset disabled={saving}>
              <label>
                <span>Application status</span>
                <select value={status} onChange={(event) => setStatus(event.target.value)}>
                  {!applicationStatuses.some((option) => option === status) && <option>{status}</option>}
                  {applicationStatuses.map((option) => (
                    <option key={option} value={option}>{statusLabel(option)}</option>
                  ))}
                </select>
              </label>
              {application.submitted_on
                ? <p className="application-date">Submitted {shortDate(application.submitted_on)}</p>
                : status === "Applied" && (
                  <label>
                    <span>Submission date</span>
                    <input type="date" value={submittedOn} max={localDate()}
                      required onChange={(event) => setSubmittedOn(event.target.value)} />
                  </label>
                )}
              <label>
                <span>Application deadline</span>
                <input type="date" value={deadline} onChange={(event) => setDeadline(event.target.value)} />
              </label>
              {sourceDeadline && (
                <p className="application-date">Discovered deadline: {shortDate(sourceDeadline)}</p>
              )}
              <label>
                <span>Referral name</span>
                <input type="text" maxLength={200} value={referral} placeholder="Who referred you, if anyone"
                  onChange={(event) => setReferral(event.target.value)} />
              </label>
              <p className="application-date">
                Status, submission date, and referral are also saved to your Google Sheet. Notes stay in CareerLift.
              </p>
              <label>
                <span>Notes</span>
                <textarea rows={4} maxLength={10000} value={notes}
                  onChange={(event) => setNotes(event.target.value)} />
              </label>
            </fieldset>
            {application.history.length > 0 && (
              <section className="application-history" aria-labelledby="application-history">
                <h3 id="application-history">Status history</h3>
                <ol>
                  {application.history.map((entry) => (
                    <li key={entry.id}>
                      <span>{statusLabel(entry.previous_status)} → {statusLabel(entry.status)}</span>
                      <time dateTime={entry.changed_at}>
                        {new Date(entry.changed_at).toLocaleDateString()}
                      </time>
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </form>
        )}
      </DialogContent>
      <DialogActions sx={{ p: 2 }}>
        <Button onClick={onClose} disabled={saving}>Close</Button>
        <Button type="submit" form="application-form" variant="contained" disabled={!application || saving}>
          {saving ? "Saving…" : "Save changes"}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
