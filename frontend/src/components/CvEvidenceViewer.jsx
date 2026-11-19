const SECTIONS = ["education", "skills", "projects", "experience"];

export default function CvEvidenceViewer({ candidate, highlight, onHighlight }) {
  const { cv_text: text, cv_extraction: ext } = candidate;
  const before = highlight ? text.slice(0, highlight.char_start) : text;
  const mark = highlight ? text.slice(highlight.char_start, highlight.char_end) : "";
  const after = highlight ? text.slice(highlight.char_end) : "";

  return (
    <div className="rounded-lg border bg-white p-4 shadow-sm">
      <h2 className="font-semibold mb-3">CV evidence — {candidate.name}</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-3 text-sm">
          {SECTIONS.map((s) => (
            <div key={s}>
              <h4 className="font-medium capitalize">{s}</h4>
              {ext[s].status === "not_verified" ? (
                <p className="rounded bg-amber-100 px-2 py-1 text-amber-800">Not verified — {ext[s].note ?? "no data extracted"}</p>
              ) : (
                <ul className="list-disc pl-5">
                  {ext[s].items.map((it, i) => (
                    <li key={i}>
                      <button className="text-left text-indigo-700 hover:underline" onClick={() => onHighlight(it)}>
                        {it.value}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
        <pre className="whitespace-pre-wrap rounded bg-slate-100 p-3 text-xs">
          {before}{mark && <mark className="bg-yellow-300">{mark}</mark>}{after}
        </pre>
      </div>
      <p className="mt-2 text-xs text-slate-500">Click an item to see its exact source text in the CV.</p>
    </div>
  );
}
