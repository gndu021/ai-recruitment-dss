import { useEffect, useState } from "react";
import { getCandidates, getRubric } from "./api.js";
import CandidateCard from "./components/CandidateCard.jsx";
import CriteriaWeightPanel from "./components/CriteriaWeightPanel.jsx";
import CvEvidenceViewer from "./components/CvEvidenceViewer.jsx";
import InterviewPlayer from "./components/InterviewPlayer.jsx";

export default function App() {
  const [rubric, setRubric] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [weights, setWeights] = useState({});
  const [selectedId, setSelectedId] = useState(null);
  const [highlight, setHighlight] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([getRubric(), getCandidates()])
      .then(([r, c]) => {
        setRubric(r);
        setWeights(Object.fromEntries(r.criteria.map((x) => [x.id, x.weight])));
        setCandidates(c);
        setSelectedId(c[0]?.id ?? null);
      })
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="p-6 text-red-700">Could not load data: {error}. Is the backend running on :8000?</p>;
  if (!rubric) return <p className="p-6">Loading…</p>;

  const selected = candidates.find((c) => c.id === selectedId);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b px-6 py-4">
        <h1 className="text-xl font-semibold">Recruitment Decision Support</h1>
        <p className="text-sm text-slate-600">
          {rubric.role} · rubric v{rubric.version} · advisory only — a human makes every hiring decision.
        </p>
      </header>
      <main className="grid gap-6 p-6 lg:grid-cols-3">
        <section className="space-y-4">
          <CriteriaWeightPanel rubric={rubric} weights={weights} onChange={setWeights} />
          {candidates.map((c) => (
            <CandidateCard key={c.id} candidate={c} rubric={rubric} weights={weights}
              selected={c.id === selectedId} onSelect={() => { setSelectedId(c.id); setHighlight(null); }} />
          ))}
        </section>
        <section className="lg:col-span-2 space-y-6">
          {selected && (
            <>
              <CvEvidenceViewer candidate={selected} highlight={highlight} onHighlight={setHighlight} />
              <InterviewPlayer interview={selected.interview} />
            </>
          )}
        </section>
      </main>
    </div>
  );
}
