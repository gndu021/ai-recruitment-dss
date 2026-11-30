import { useEffect, useMemo, useRef } from "react";
import { useI18n } from "../../i18n.jsx";

const SECTIONS = ["skills", "projects", "experience", "education", "certificates"];
const span = (item) => ({ start: item.char_start, end: item.char_end });
const same = (a, b) => a && b && a.start === b.start && a.end === b.end;

// Field ids named in a backend warning message, e.g. "Not verified: education, projects[*].role. …"
const FIELD_RE = /projects\[\*\]\.(?:tech_stack|role|summary)|\b(?:education|skills|projects|experience|certificates)\b/g;
const listedFields = (message) => [...new Set(message.match(FIELD_RE) || [])];

function Badge({ ok, children, warn }) {
  const cls = warn ? "bg-warn-bg text-warn" : ok ? "bg-info-bg text-info" : "border border-dashed border-ink-400 bg-white text-ink-700";
  return <span className={`flex-none rounded-md px-2 py-[3px] text-xs font-bold ${cls}`}>{children}</span>;
}

function WarningCard({ w, profile, onShow }) {
  const { t } = useI18n();
  const fieldLabel = (f) => t(`field.${f.replace("[*]", "")}`);
  let text = t(`warn.${w.code}.text`);
  if (w.code === "unsupported_skills") {
    text = t("warn.unsupported_skills.count", { n: profile.unsupported_skills.length, total: profile.skills.length });
  } else if (w.code === "not_verified" || w.code === "needs_clarification") {
    const fields = listedFields(w.message).map(fieldLabel).join(", ");
    text = t(`warn.${w.code}.fields`, { fields });
  }
  return (
    <div className="flex flex-col gap-1.5 rounded-[10px] border border-warn-line bg-white p-3.5">
      <span className="text-sm font-bold">{t(`warn.${w.code}.title`)}</span>
      <span className="text-[13px] leading-normal text-ink-700">{text}</span>
      {w.evidence.length > 0 && (
        <button type="button" onClick={() => onShow(span(w.evidence[0]))}
          className="min-h-8 self-start py-1.5 text-[13px] font-semibold text-brand hover:text-brand-dark">{t("cv.showInCv")}</button>
      )}
    </div>
  );
}

function CvText({ text, items, selected }) {
  const markRef = useRef(null);
  useEffect(() => { markRef.current?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [selected]);

  // Split the raw text at every span boundary; mark extracted parts and the selected span.
  const parts = useMemo(() => {
    const cuts = new Set([0, text.length]);
    items.forEach((s) => { cuts.add(s.start); cuts.add(s.end); });
    if (selected) { cuts.add(selected.start); cuts.add(selected.end); }
    const points = [...cuts].filter((n) => n >= 0 && n <= text.length).sort((a, b) => a - b);
    return points.slice(0, -1).map((a, i) => {
      const b = points[i + 1];
      return { a, b, extracted: items.some((s) => s.start <= a && s.end >= b),
        selected: !!selected && selected.start <= a && selected.end >= b };
    });
  }, [text, items, selected]);

  let firstSelected = true;
  return (
    <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-[1.75] text-ink-800">
      {parts.map((p) => {
        const content = text.slice(p.a, p.b);
        if (p.selected) {
          const ref = firstSelected ? markRef : undefined;
          firstSelected = false;
          return <mark key={p.a} ref={ref} className="rounded-sm bg-mark px-0.5 text-ink shadow-[0_0_0_2px_#D97706]">{content}</mark>;
        }
        return p.extracted ? <span key={p.a} className="border-b-2 border-dotted border-brand-light">{content}</span>
          : <span key={p.a}>{content}</span>;
      })}
    </pre>
  );
}

export default function CvTab({ candidate, selected, onSelect, focusSection }) {
  const { t } = useI18n();
  const profile = candidate.extracted_profile;
  const sectionRefs = useRef({});

  useEffect(() => {
    if (focusSection?.section) sectionRefs.current[focusSection.section]?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [focusSection]);

  if (!profile || !candidate.cv_text) {
    return <section className="card p-6 text-sm text-ink-600">{t("cv.none")}</section>;
  }

  const unsupported = new Set(profile.unsupported_skills.map((s) => s.name.toLowerCase()));
  const allSpans = SECTIONS.flatMap((s) => profile[s] || []).map(span);
  const label = {
    skills: (it) => it.name,
    projects: (it) => it.title,
    experience: (it) => it.title,
    education: (it) => [it.degree, it.field].filter(Boolean).join(" · ") || it.source_snippet,
    certificates: (it) => it.name,
  };

  return (
    <div className="flex flex-col gap-5">
      {profile.warnings.length > 0 && (
        <section ref={(el) => { sectionRefs.current.warnings = el; }} aria-labelledby="warnings"
          className={`flex flex-col gap-3 rounded-[14px] border bg-warn-soft px-6 py-5 ${
            focusSection?.section === "warnings" ? "border-2 border-brand" : "border-warn-line"}`}>
          <h2 id="warnings" className="flex items-center gap-2 text-[15px] font-bold text-warn">
            <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4"
              strokeLinecap="round" strokeLinejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
              <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></svg>
            {t("cv.warnings")}
          </h2>
          <div className="grid grid-cols-[repeat(auto-fit,minmax(260px,1fr))] gap-3">
            {profile.warnings.map((w, i) => <WarningCard key={i} w={w} profile={profile} onShow={onSelect} />)}
          </div>
        </section>
      )}

      <div className="flex flex-wrap items-start gap-5">
        <section aria-labelledby="extracted" className="card flex min-w-0 flex-[1_1_380px] flex-col">
          <div className="flex flex-col gap-1 border-b border-line px-5 py-[18px]">
            <h2 id="extracted" className="font-display text-lg font-semibold">{t("cv.extracted")}</h2>
            <span className="text-[13px] text-ink-600">{t("cv.extractedHint")}</span>
          </div>
          <div className="flex flex-col gap-1 p-2">
            {SECTIONS.map((section) => {
              const items = profile[section] || [];
              const verified = profile.section_status[section] === "verified";
              const focused = focusSection?.section === section;
              return (
                <div key={section} ref={(el) => { sectionRefs.current[section] = el; }}
                  className={`flex flex-col gap-1 rounded-xl p-2 ${focused ? "ring-2 ring-brand" : ""}`}>
                  <h3 className="px-1 pt-1 text-xs font-bold uppercase tracking-[0.06em] text-ink-600">{t(`section.${section}`)}</h3>
                  {!verified && (
                    <p className="mx-1 rounded-lg border border-dashed border-ink-400 px-3 py-2 text-[13px] text-ink-700">{t("cv.sectionMissing")}</p>
                  )}
                  {section === "skills" && items.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 px-1 pb-1">
                      {items.map((it, i) => {
                        const on = same(selected, span(it));
                        const unused = unsupported.has(it.name.toLowerCase());
                        return (
                          <button key={i} type="button" aria-pressed={on} onClick={() => onSelect(span(it))}
                            title={unused ? t("cv.unused") : t("cv.used")}
                            className={`inline-flex items-center gap-1.5 rounded-lg border-2 px-2.5 py-1 text-[13px] font-semibold ${
                              on ? "border-brand bg-brand-25" : unused ? "border-transparent bg-warn-bg text-warn" : "border-transparent bg-info-bg text-info"}`}>
                            {it.name}
                          </button>
                        );
                      })}
                      <span className="basis-full pt-1 text-xs text-ink-600">
                        <span className="mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-info-bg align-middle" />{t("cv.used")}
                        <span className="ml-3 mr-1 inline-block h-2.5 w-2.5 rounded-sm bg-warn-bg align-middle" />{t("cv.unused")}
                      </span>
                    </div>
                  )}
                  {section !== "skills" && items.map((it, i) => {
                    const on = same(selected, span(it));
                    return (
                      <button key={i} type="button" aria-pressed={on} onClick={() => onSelect(span(it))}
                        className={`flex w-full items-start gap-3 rounded-[10px] border-2 p-2.5 text-left ${
                          on ? "border-brand bg-brand-25" : "border-transparent bg-white hover:bg-line-faint"}`}>
                        <span className="flex min-w-0 flex-1 flex-col gap-1">
                          <span className="text-sm font-semibold text-ink">{label[section](it)}</span>
                          {section === "projects" && it.tech_stack.length > 0 && (
                            <span className="text-xs text-ink-600">{it.tech_stack.join(" · ")}</span>
                          )}
                          {section === "projects" && (
                            <span className="flex flex-wrap gap-1.5 pt-0.5">
                              {["tech_stack", "role", "summary"].map((f) => (
                                <Badge key={f} ok={it.field_status[f] === "verified"}>
                                  {t(`project.${f}`)}: {it.field_status[f] === "verified" ? t("status.verified") : t("status.not_verified")}
                                </Badge>
                              ))}
                            </span>
                          )}
                        </span>
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </section>

        <section aria-labelledby="cvtext" className="card flex min-w-0 flex-[1.4_1_480px] flex-col">
          <div className="flex flex-col gap-1 border-b border-line px-6 py-[18px]">
            <h2 id="cvtext" className="font-display text-lg font-semibold">{t("cv.text")}</h2>
            <span className="text-[13px] text-ink-600">{t("cv.fairness")}</span>
          </div>
          <div className="max-h-[900px] overflow-y-auto p-6">
            <CvText text={candidate.cv_text} items={allSpans} selected={selected} />
          </div>
        </section>
      </div>
    </div>
  );
}
