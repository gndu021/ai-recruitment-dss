import { defaultWeights } from "../weights.js";

const sum = (obj) => Object.values(obj).reduce((a, b) => a + b, 0);
const isOne = (x) => Math.abs(x - 1) < 1e-6;

function Slider({ label, value, onChange }) {
  return (
    <label className="block mb-2 text-sm">
      <span className="flex justify-between"><span>{label}</span><span>{Math.round(value * 100)}%</span></span>
      <input type="range" min="0" max="100" step="5" className="w-full" value={Math.round(value * 100)}
        onChange={(e) => onChange(Number(e.target.value) / 100)} />
    </label>
  );
}

function Total({ value }) {
  const ok = isOne(value);
  return (
    <p className={`text-xs ${ok ? "text-green-700" : "text-red-700"}`}>
      Total: {Math.round(value * 100)}% {ok ? "✓" : "— must equal 100%"}
    </p>
  );
}

export default function CriteriaWeightPanel({ rubric, weights, onChange }) {
  const setComponent = (id, v) => onChange({ ...weights, component: { ...weights.component, [id]: v } });
  const setCriterion = (cid, id, v) =>
    onChange({ ...weights, criteria: { ...weights.criteria, [cid]: { ...weights.criteria[cid], [id]: v } } });

  return (
    <div className="rounded-lg bg-white p-4 shadow-sm border">
      <h2 className="font-semibold mb-2">Weights</h2>
      <h3 className="text-xs font-medium uppercase text-slate-500 mb-1">Final score</h3>
      {rubric.components.map((c) => (
        <Slider key={c.id} label={c.name} value={weights.component[c.id]} onChange={(v) => setComponent(c.id, v)} />
      ))}
      <Total value={sum(weights.component)} />
      {rubric.components.map((c) => (
        <details key={c.id} className="mt-3">
          <summary className="cursor-pointer text-xs font-medium uppercase text-slate-500">{c.name} criteria</summary>
          <div className="mt-2">
            {c.criteria.map((k) => (
              <Slider key={k.id} label={k.name} value={weights.criteria[c.id][k.id]}
                onChange={(v) => setCriterion(c.id, k.id, v)} />
            ))}
            <Total value={sum(weights.criteria[c.id])} />
          </div>
        </details>
      ))}
      <button className="mt-3 text-sm underline" onClick={() => onChange(defaultWeights(rubric))}>
        Reset to IE defaults
      </button>
      <p className="mt-3 text-xs text-slate-500">
        Excluded from scoring: {rubric.excluded_criteria.map((e) => e.id.replaceAll("_", " ")).join(", ")}.
      </p>
    </div>
  );
}
