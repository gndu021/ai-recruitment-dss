import { humanize } from "../format.js";

const SECTIONS = {
  skills: (it) => it.name,
  projects: (it) => (it.tech_stack?.length ? `${it.title} (${it.tech_stack.join(", ")})` : it.title),
  education: (it) => [it.degree, it.field].filter(Boolean).join(" ") || it.source_snippet,
  experience: (it) => it.title,
  certificates: (it) => it.name,
};

function NotVerifiedBadge({ children }) {
  return <span className="ml-1 rounded bg-amber-100 px-1 text-xs text-amber-800">{children}</span>;
}

function ProjectFieldStatus({ project }) {
  const missing = Object.entries(project.field_status ?? {}).filter(([, s]) => s === "not_verified");
  if (!missing.length) return null;
  return <NotVerifiedBadge>not verified: {missing.map(([f]) => humanize(f)).join(", ")}</NotVerifiedBadge>;
}

export default function CvEvidenceViewer({ candidate, highlight, onHighlight }) {
  const text = candidate.cv_text ?? "";
  const profile = candidate.extracted_profile;
  const before = highlight ? text.slice(0, highlight.char_start) : text;
  const mark = highlight ? text.slice(highlight.char_start, highlight.char_end) : "";
  const after = highlight ? text.slice(highlight.char_end) : "";
  const unsupported = new Set((profile?.unsupported_skills ?? []).map((s) => s.name.toLowerCase()));

  return (
    <div className="rounded-lg border bg-white p-4 shadow-sm">
      <h2 className="font-semibold mb-3">CV evidence — {candidate.anonymized_code}</h2>
      {!profile ? (
        <p className="rounded bg-amber-100 px-2 py-1 text-sm text-amber-800">Not verified — CV not parsed yet.</p>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-3 text-sm">
            {profile.warnings?.length > 0 && (
              <ul className="space-y-1">
                {profile.warnings.map((w, i) => (
                  <li key={i} className="rounded bg-amber-50 border border-amber-200 px-2 py-1 text-xs text-amber-900">
                    <span className="font-medium">{humanize(w.code)}</span> — {w.message}
                    {w.evidence?.[0] && (
                      <button className="ml-1 underline" onClick={() => onHighlight(w.evidence[0])}>show</button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {Object.entries(SECTIONS).map(([section, label]) => (
              <div key={section}>
                <h4 className="font-medium capitalize">{section}</h4>
                {profile.section_status[section] === "not_verified" ? (
                  <p className="rounded bg-amber-100 px-2 py-1 text-amber-800">
                    Not verified — section not found in CV; absence is not assumed.
                  </p>
                ) : (
                  <ul className="list-disc pl-5">
                    {profile[section].map((it, i) => (
                      <li key={i}>
                        <button className="text-left text-indigo-700 hover:underline" onClick={() => onHighlight(it)}>
                          {label(it)}
                        </button>
                        {section === "skills" && unsupported.has(it.name.toLowerCase()) && (
                          <NotVerifiedBadge>no evidence in projects/experience</NotVerifiedBadge>
                        )}
                        {section === "projects" && <ProjectFieldStatus project={it} />}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
            <p className="text-xs text-slate-500">Extractor: {profile.extractor}</p>
          </div>
          <pre className="whitespace-pre-wrap rounded bg-slate-100 p-3 text-xs">
            {before}{mark && <mark className="bg-yellow-300">{mark}</mark>}{after}
          </pre>
        </div>
      )}
      <p className="mt-2 text-xs text-slate-500">Click an item to see its exact source text in the CV.</p>
    </div>
  );
}
