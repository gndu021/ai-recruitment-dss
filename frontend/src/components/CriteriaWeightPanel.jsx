export default function CriteriaWeightPanel({ rubric, weights, onChange }) {
  const total = Object.values(weights).reduce((a, b) => a + b, 0);
  const valid = Math.abs(total - 1) < 1e-6;
  const reset = () => onChange(Object.fromEntries(rubric.criteria.map((c) => [c.id, c.weight])));

  return (
    <div className="rounded-lg bg-white p-4 shadow-sm border">
      <h2 className="font-semibold mb-2">Criteria weights</h2>
      {rubric.criteria.map((c) => (
        <label key={c.id} className="block mb-2 text-sm">
          <span className="flex justify-between"><span>{c.name}</span><span>{(weights[c.id] * 100).toFixed(0)}%</span></span>
          <input type="range" min="0" max="100" step="5" className="w-full"
            value={Math.round(weights[c.id] * 100)}
            onChange={(e) => onChange({ ...weights, [c.id]: Number(e.target.value) / 100 })} />
        </label>
      ))}
      <p className={`text-sm ${valid ? "text-green-700" : "text-red-700"}`}>
        Total: {(total * 100).toFixed(0)}% {valid ? "✓" : "— must equal 100%"}
      </p>
      <button className="mt-2 text-sm underline" onClick={reset}>Reset to rubric defaults</button>
      <p className="mt-3 text-xs text-slate-500">
        Excluded from scoring: {rubric.excluded_criteria.map((e) => e.id.replaceAll("_", " ")).join(", ")}.
      </p>
    </div>
  );
}
