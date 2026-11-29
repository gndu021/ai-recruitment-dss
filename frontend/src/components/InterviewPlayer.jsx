import { useRef } from "react";
import { formatSeconds, humanize } from "../format.js";

export default function InterviewPlayer({ analysis }) {
  const mediaRef = useRef(null);
  if (!analysis) {
    return (
      <div className="rounded-lg border bg-white p-4 shadow-sm">
        <h2 className="font-semibold">Interview</h2>
        <p className="mt-2 rounded bg-amber-100 px-2 py-1 text-sm text-amber-800">
          Not verified — no interview recording or transcript available.
        </p>
      </div>
    );
  }
  const seek = (sec) => {
    if (mediaRef.current) { mediaRef.current.currentTime = sec; mediaRef.current.play().catch(() => {}); }
  };
  const observationsAt = (sec) => analysis.rubric_observations.filter((o) => o.timestamp_start === sec);

  return (
    <div className="rounded-lg border bg-white p-4 shadow-sm">
      <h2 className="font-semibold mb-2">Interview transcript</h2>
      {/* feat/frontend-ui: switch to <video> with the stored recording (project_guide.md 2.2 rule 3) */}
      <audio ref={mediaRef} controls className="mb-3 w-full" />
      <ul className="space-y-2 text-sm">
        {analysis.transcript_segments.map((s) => (
          <li key={s.start_sec}>
            <button className="mr-2 font-mono text-indigo-700 hover:underline" onClick={() => seek(s.start_sec)}>
              [{formatSeconds(s.start_sec)}]
            </button>
            <strong>{s.speaker}:</strong> {s.text}
            {s.uncertainty_reasons?.length > 0 && (
              <span
                className="ml-2 rounded bg-amber-100 px-1 text-xs text-amber-800"
                title={s.speaker_source === "heuristic" ? "Speaker inferred automatically; please confirm" : undefined}
              >
                check: {s.uncertainty_reasons.map(humanize).join(", ")}
              </span>
            )}
            {observationsAt(s.start_sec).map((o, i) => (
              <div key={i} className="ml-6 mt-1 rounded bg-slate-100 p-2 text-xs">
                <span className="font-medium">{humanize(o.criterion_id)}</span> — {o.observation}
                {o.uncertainty_flag && (
                  <span className="ml-2 rounded bg-amber-100 px-1 text-amber-800">
                    uncertain: {o.uncertainty_reasons.map(humanize).join(", ")}
                  </span>
                )}
              </div>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}
