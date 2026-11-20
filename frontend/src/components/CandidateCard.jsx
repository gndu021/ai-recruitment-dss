import { useEffect, useState } from "react";
import { simulateScore } from "../api.js";
import { humanize } from "../format.js";

// Demo ratings for illustration only: in the real flow a reviewer enters/confirms these.
// null => "not verified" (never treated as zero).
function demoRatings(candidate) {
  const status = candidate.extracted_profile?.section_status ?? {};
  const interviewed = Boolean(candidate.interview_analysis);
  return {
    coding_exercise: null,
    technical_interview: interviewed ? 70 : null,
    relevant_projects: status.projects === "verified" ? 75 : null,
    cs_foundations: status.skills === "verified" ? 65 : null,
    tech_communication: interviewed ? 70 : null,
  };
}

export default function CandidateCard({ candidate, weights, selected, onSelect }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const total = Object.values(weights).reduce((a, b) => a + b, 0);

  useEffect(() => {
    if (Math.abs(total - 1) > 1e-6) { setError("Weights must sum to 100%"); setResult(null); return; }
    setError(null);
    simulateScore({ ratings: demoRatings(candidate), weights }).then(setResult).catch((e) => setError(e.message));
  }, [candidate, weights, total]);

  return (
    <div onClick={onSelect}
      className={`cursor-pointer rounded-lg border bg-white p-4 shadow-sm ${selected ? "ring-2 ring-indigo-500" : ""}`}>
      <div className="flex items-baseline justify-between">
        <h3 className="font-semibold">{candidate.anonymized_code}</h3>
        <span className="text-2xl font-bold">{result ? result.total_indicative_score.toFixed(1) : "—"}</span>
      </div>
      <p className="text-xs text-slate-500">status: {candidate.status}</p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {result && (
        <>
          <ul className="mt-2 space-y-1 text-xs">
            {result.criterion_scores.map((c) => (
              <li key={c.criterion_id} className="flex justify-between">
                <span>{humanize(c.criterion_id)}</span>
                {c.status === "not_verified"
                  ? <span className="rounded bg-amber-100 px-1 text-amber-800">not verified</span>
                  : <span>{c.human_final_score} × {c.weight.toFixed(2)} = {c.weighted_contribution.toFixed(1)}</span>}
              </li>
            ))}
          </ul>
          {!result.complete && (
            <p className="mt-2 text-xs text-amber-800">
              Incomplete: unverified criteria are not scored as zero and need human follow-up.
            </p>
          )}
          <p className="mt-2 text-xs text-slate-500">{result.advisory_notice} (demo ratings)</p>
        </>
      )}
    </div>
  );
}
