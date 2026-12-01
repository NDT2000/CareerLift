import type { Job } from "./application";

export type MatchReview = {
  id: number;
  source: string;
  title: string;
  company: string;
  location: string;
  apply_url: string | null;
  candidates: Job[];
};

export default function MatchReviews({ reviews, disabled, onResolve }: {
  reviews: MatchReview[];
  disabled: boolean;
  onResolve: (reviewId: number, jobId: number | null) => void;
}) {
  if (!reviews.length) return null;

  return (
    <section className="board-results board-match-reviews" aria-labelledby="review-matches">
      <div className="board-section-title">
        <h2 id="review-matches">Review matches</h2>
        <span>{reviews.length} pending</span>
      </div>
      {reviews.map((review) => (
        <article key={review.id} className="board-match">
          <div className="board-match-header">
            <div>
              <h3>{review.title}</h3>
              <p>{[review.company, review.location, review.source].filter(Boolean).join(" · ")}</p>
            </div>
            {review.apply_url && (
              <a className="board-posting" href={review.apply_url} target="_blank"
                rel="noopener noreferrer">Open incoming posting</a>
            )}
          </div>
          <ul aria-label="Possible matches">
            {review.candidates.map((candidate) => (
              <li key={candidate.id}>
                <div>
                  <strong>{candidate.title}</strong>
                  <p>{[candidate.company, candidate.location, candidate.sources.join(", ")]
                    .filter(Boolean).join(" · ")}</p>
                </div>
                <div className="board-match-actions">
                  {candidate.apply_url && (
                    <a className="board-posting" href={candidate.apply_url} target="_blank"
                      rel="noopener noreferrer">Open saved posting</a>
                  )}
                  <button type="button" disabled={disabled}
                    onClick={() => onResolve(review.id, candidate.id)}>Link to this job</button>
                </div>
              </li>
            ))}
          </ul>
          <button className="board-job-title" type="button" disabled={disabled}
            onClick={() => onResolve(review.id, null)}>Keep as a separate job</button>
        </article>
      ))}
    </section>
  );
}
