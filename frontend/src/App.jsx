import { useEffect, useState } from "react";
import { getActiveRubric, getCandidate, getCandidates } from "./api.js";
import CandidateCard from "./components/CandidateCard.jsx";
import CriteriaWeightPanel from "./components/CriteriaWeightPanel.jsx";
import CvEvidenceViewer from "./components/CvEvidenceViewer.jsx";
import InterviewPlayer from "./components/InterviewPlayer.jsx";
import { defaultWeights } from "./weights.js";


export default function App() {
  const [rubric, setRubric] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [weights, setWeights] = useState({});
  const [selectedId, setSelectedId] = useState(null);
  const [highlight, setHighlight] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    (async () => {
      const [r, list] = await Promise.all([getActiveRubric(), getCandidates()]);
      const details = await Promise.all(list.map((c) => getCandidate(c.id)));
      setRubric(r);
      setWeights(defaultWeights(r));
      setCandidates(details);
      setSelectedId(details[0]?.id ?? null);
    })().catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="p-6 text-red-700">Could not load data: {error}. Is the backend running on :8000?</p>;
  if (!rubric) return <p className="p-6">Loading…</p>;

  const selected = candidates.find((c) => c.id === selectedId);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b px-6 py-4">
        <h1 className="text-xl font-semibold">Recruitment Decision Support</h1>
        <p className="text-sm text-slate-600">
          {rubric.job_role_title} · scoring model v{rubric.version} (
          {rubric.components.map((c) => `${c.name} ${Math.round(c.weight * 100)}%`).join(" + ")}) (approved by {rubric.approved_by}) · advisory only — a
          human makes every hiring decision.
        </p>
      </header>
      <main className="grid gap-6 p-6 lg:grid-cols-3">
        <section className="space-y-4">
          <CriteriaWeightPanel rubric={rubric} weights={weights} onChange={setWeights} />
          {candidates.map((c) => (
            <CandidateCard key={c.id} candidate={c} weights={weights} selected={c.id === selectedId}
              onSelect={() => { setSelectedId(c.id); setHighlight(null); }} />
          ))}
        </section>
        <section className="lg:col-span-2 space-y-6">
          {selected && (
            <>
              <CvEvidenceViewer candidate={selected} highlight={highlight} onHighlight={setHighlight} />
              <InterviewPlayer analysis={selected.interview_analysis} />
            </>
          )}
        </section>
      </main>
    </div>
  );
}
