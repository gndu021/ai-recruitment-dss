import { useEffect, useState } from "react";
import { score } from "../api.js";

// Demo ratings: a human reviewer would enter/confirm these. null => "not verified".
function demoRatings(candidate) {
  const hasProjects = candidate.cv_extraction.projects.status === "verified";
  return {
    coding_exercise_performance: null,
    technical_interview_answers: candidate.interview ? 70 : null,
    relevant_projects_and_practical_work: hasProjects ? 75 : null,
    core_software_engineering_foundations: candidate.cv_extraction.skills.status === "verified" ? 65 : null,
    job_relevant_communication: candidate.interview ? 70 : null,
  };
}

export default function CandidateCard({ candidate, weights, selected, onSelect }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const total = Object.values(weights).reduce((a, b) => a + b, 0);

  useEffect(() => {
    if (Math.abs(total - 1) > 1e-6) { setError("Weights must sum to 100%"); setResult(null); return; }
    setError(null);
    score({ ratings: demoRatings(candidate), weights }).then(setResult).catch((e) => setError(e.message));
  }, [candidate, weights, total]);

  return (
    <div onClick={onSelect}
      className={`cursor-pointer rounded-lg border bg-white p-4 shadow-sm ${selected ? "ring-2 ring-indigo-500" : ""}`}>
      <div className="flex items-baseline justify-between">
        <h3 className="font-semibold">{candidate.name}</h3>
        <span className="text-2xl font-bold">{result ? result.score.toFixed(1) : "—"}</span>
      </div>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {result && (
        <>
          <ul className="mt-2 space-y-1 text-xs">
            {result.breakdown.map((b) => (
              <li key={b.criterion} className="flex justify-between">
                <span>{b.criterion.replaceAll("_", " ")}</span>
                {b.status === "not_verified"
                  ? <span className="rounded bg-amber-100 px-1 text-amber-800">not verified</span>
                  : <span>{b.rating} × {b.weight.toFixed(2)} = {b.contribution.toFixed(1)}</span>}
              </li>
            ))}
          </ul>
          {!result.complete && (
            <p className="mt-2 text-xs text-amber-800">
              Incomplete: unverified criteria are not scored as zero and need human follow-up.
            </p>
          )}
          <p className="mt-2 text-xs text-slate-500">Demo ratings for illustration; reviewer confirmation required.</p>
        </>
      )}
    </div>
  );
}
