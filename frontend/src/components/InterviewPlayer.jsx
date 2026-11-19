import { useRef } from "react";

export default function InterviewPlayer({ interview }) {
  const audioRef = useRef(null);
  if (!interview) {
    return (
      <div className="rounded-lg border bg-white p-4 shadow-sm">
        <h2 className="font-semibold">Interview</h2>
        <p className="mt-2 rounded bg-amber-100 px-2 py-1 text-sm text-amber-800">Not verified — no interview recording or transcript available.</p>
      </div>
    );
  }
  const seek = (s) => { if (audioRef.current) { audioRef.current.currentTime = s; audioRef.current.play(); } };
  const commentsAt = (sec) => interview.comments.filter((c) => c.seconds === sec);

  return (
    <div className="rounded-lg border bg-white p-4 shadow-sm">
      <h2 className="font-semibold mb-2">Interview transcript</h2>
      {/* Set src to the stored recording once audio upload is implemented */}
      <audio ref={audioRef} controls className="mb-3 w-full" />
      <ul className="space-y-2 text-sm">
        {interview.segments.map((s) => (
          <li key={s.seconds}>
            <button className="mr-2 font-mono text-indigo-700 hover:underline" onClick={() => seek(s.seconds)}>[{s.timestamp}]</button>
            <strong>{s.speaker}:</strong> {s.text}
            {commentsAt(s.seconds).map((c, i) => (
              <div key={i} className="ml-6 mt-1 rounded bg-slate-100 p-2 text-xs">
                <span className="font-medium">{c.criterion.replaceAll("_", " ")}</span> — {c.comment}
                {c.uncertainty.flag && (
                  <span className="ml-2 rounded bg-amber-100 px-1 text-amber-800">
                    uncertain: {c.uncertainty.reasons.join(", ")}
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
