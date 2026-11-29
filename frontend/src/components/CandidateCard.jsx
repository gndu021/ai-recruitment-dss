import { useEffect, useState } from "react";
import { simulateScore } from "../api.js";
import { humanize } from "../format.js";

const sum = (obj) => Object.values(obj).reduce((a, b) => a + b, 0);
const isOne = (x) => Math.abs(x - 1) < 1e-6;

// Demo ratings for illustration only: in the real flow a reviewer enters/confirms these.
// null => "not verified" (never zero). No interview => interview component is "missing".
function demoRatings(candidate) {
  const s = candidate.extracted_profile?.section_status ?? {};
  const v = (ok, score) => (ok ? score : null);
  const ratings = {
    cv: {
      technical_skills: v(s.skills === "verified", 65),
      projects: v(s.projects === "verified", 70),
      experience: v(s.experience === "verified", 60),
      education: v(s.education === "verified", 60),
      certificates: null,
      evidence_clarity: v(s.projects === "verified", 60),
    },
  };
  if (candidate.interview_analysis) {
    ratings.interview = { technical_accuracy: 70, problem_solving: 65, software_fundamentals: 65, explanation_clarity: 70 };
  }
  return ratings;
}

const STATUS_TEXT = {
  complete: null,
  missing_component: "CV-only pre-evaluation: no final score until the interview is assessed.",
  incomplete: "Incomplete: unverified criteria are not scored as zero and need human follow-up.",
};

export default function CandidateCard({ candidate, weights, selected, onSelect }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const valid = isOne(sum(weights.component)) && Object.values(weights.criteria).every((w) => isOne(sum(w)));

  useEffect(() => {
    if (!valid) { setError("Weights must sum to 100%"); setResult(null); return; }
    setError(null);
    simulateScore({ ratings: demoRatings(candidate), weights: weights.criteria, component_weights: weights.component })
      .then(setResult).catch((e) => setError(e.message));
  }, [candidate, weights, valid]);

  return (
    <div onClick={onSelect}
      className={`cursor-pointer rounded-lg border bg-white p-4 shadow-sm ${selected ? "ring-2 ring-indigo-500" : ""}`}>
      <div className="flex items-baseline justify-between">
        <h3 className="font-semibold">{candidate.anonymized_code}</h3>
        <span className="text-2xl font-bold" title="Final indicative score">
          {result?.total_indicative_score != null ? result.total_indicative_score.toFixed(1) : "—"}
        </span>
      </div>
      <p className="text-xs text-slate-500">status: {candidate.status}</p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {result && (
        <>
          {result.components.map((c) => (
            <div key={c.component_id} className="mt-2">
              <div className="flex justify-between text-xs font-medium">
                <span>{humanize(c.component_id)} ({Math.round(c.weight * 100)}%)</span>
                {c.status === "missing"
                  ? <span className="rounded bg-amber-100 px-1 text-amber-800">not assessed</span>
                  : <span>{c.score.toFixed(1)}{c.status === "incomplete" ? " (incomplete)" : ""}</span>}
              </div>
              {c.status !== "missing" && (
                <ul className="mt-1 space-y-0.5 text-xs text-slate-600">
                  {c.criterion_scores.map((k) => (
                    <li key={k.criterion_id} className="flex justify-between">
                      <span>{humanize(k.criterion_id)}</span>
                      {k.status === "not_verified"
                        ? <span className="rounded bg-amber-100 px-1 text-amber-800">not verified</span>
                        : <span>{k.human_final_score} × {k.weight.toFixed(2)} = {k.weighted_contribution.toFixed(1)}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
          {STATUS_TEXT[result.final_status] && (
            <p className="mt-2 text-xs text-amber-800">{STATUS_TEXT[result.final_status]}</p>
          )}
          <p className="mt-2 text-xs text-slate-500">{result.advisory_notice} (demo ratings)</p>
        </>
      )}
    </div>
  );
}
