import { chartData, type ChartBar, type Job } from "./application";

function BarList({ id, title, bars, unit }: { id: string; title: string; bars: ChartBar[]; unit: string }) {
  const max = Math.max(1, ...bars.map((bar) => bar.value));
  return (
    <figure className="board-chart" aria-labelledby={id}>
      <figcaption id={id}>{title}</figcaption>
      {bars.length ? (
        <ul className="board-bars">
          {bars.map((bar) => (
            <li key={bar.label} title={`${bar.label}: ${bar.value} ${unit}`}>
              <span className="board-bar-label">{bar.label}</span>
              <span className="board-bar-track">
                <span className="board-bar" style={{ width: `${(bar.value / max) * 100}%` }} />
              </span>
              <span className="board-bar-value">{bar.value}</span>
            </li>
          ))}
        </ul>
      ) : <p className="board-chart-empty">No jobs to show.</p>}
    </figure>
  );
}

function WeeklyColumns({ bars }: { bars: ChartBar[] }) {
  const max = Math.max(1, ...bars.map((bar) => bar.value));
  const total = bars.reduce((sum, bar) => sum + bar.value, 0);
  return (
    <figure className="board-chart" aria-labelledby="chart-weekly">
      <figcaption id="chart-weekly">
        Applications submitted per week <span>{total} in {bars.length} weeks</span>
      </figcaption>
      <ol className="board-columns">
        {bars.map((bar) => (
          <li key={bar.label} title={`Week of ${bar.label}: ${bar.value} submitted`}
            aria-label={`Week of ${bar.label}: ${bar.value} submitted`}>
            <span className="board-column-value">{bar.value || ""}</span>
            <span className="board-column-track">
              <span className="board-column" style={{ height: `${(bar.value / max) * 100}%` }} />
            </span>
            <span className="board-column-label">{bar.label}</span>
          </li>
        ))}
      </ol>
    </figure>
  );
}

export default function DashboardCharts({ jobs, now }: { jobs: Job[]; now?: Date }) {
  const { byStatus, weekly, byCountry } = chartData(jobs, now);
  return (
    <section className="board-charts" aria-labelledby="charts-title">
      <h2 id="charts-title" className="board-visually-hidden">Charts</h2>
      <WeeklyColumns bars={weekly} />
      <BarList id="chart-status" title="Jobs by status" bars={byStatus} unit="jobs" />
      <BarList id="chart-country" title="Jobs by country" bars={byCountry} unit="jobs" />
    </section>
  );
}
