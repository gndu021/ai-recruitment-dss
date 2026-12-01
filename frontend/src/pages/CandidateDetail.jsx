import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getActiveRubric, getCandidate } from "../api.js";
import { useAuth } from "../auth.jsx";
import CvTab from "../components/detail/CvTab.jsx";
import EraseModal from "../components/detail/EraseModal.jsx";
import HistoryTab from "../components/detail/HistoryTab.jsx";
import InterviewTab from "../components/detail/InterviewTab.jsx";
import ScoringTab from "../components/detail/ScoringTab.jsx";
import { readerName } from "../components/detail/labels.js";
import { CV_EVIDENCE_SECTION } from "../criteria.js";
import { formatDateTime, formatScore } from "../format.js";
import { useI18n } from "../i18n.jsx";
import { StatusPill } from "./Candidates.jsx";

function ScoreBox({ label, value, dark, note }) {
  return (
    <div className={`flex min-w-[130px] flex-col gap-0.5 rounded-xl px-[18px] py-3 ${dark ? "bg-ink text-white" : "border border-line"}`}>
      <span className={`text-xs font-medium ${dark ? "text-line-strong" : "text-ink-600"}`}>{label}</span>
      <span className="font-display text-[26px] font-semibold tabular-nums">{value}</span>
      {note && <span className={`text-[11px] ${dark ? "text-line-strong" : "text-ink-600"}`}>{note}</span>}
    </div>
  );
}

export default function CandidateDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const { t, locale } = useI18n();
  const [candidate, setCandidate] = useState(null);
  const [rubric, setRubric] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("cv");
  const [selected, setSelected] = useState(null);      // highlighted CV span {start, end}
  const [focusSection, setFocusSection] = useState(null);
  const [jump, setJump] = useState(null);              // {time, n} request to seek the recording
  const [historyKey, setHistoryKey] = useState(0);
  const [erasing, setErasing] = useState(false);

  const load = useCallback(() => Promise.all([getCandidate(id), getActiveRubric()])
    .then(([c, r]) => { setCandidate(c); setRubric(r); setHistoryKey((k) => k + 1); })
    .catch((e) => setError(e.message)), [id]);

  useEffect(() => { load(); }, [load]);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!candidate || !rubric) return <p className="text-ink-600">{t("detail.loading")}</p>;

  const isReviewer = user.role === "hr_reviewer";

  // Erased (KVKK): only the code and the audit trail remain.
  if (candidate.status === "erased") {
    return (
      <>
        <Link to="/" className="self-start text-sm font-semibold text-ink-600 no-underline">{t("common.back")}</Link>
        <section className="card flex flex-col gap-3 p-6">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-[30px] font-semibold tracking-[-0.01em]">{candidate.anonymized_code}</h1>
            <StatusPill status={candidate.status} />
          </div>
          <p className="text-sm text-ink-700">{t("erase.done", { date: formatDateTime(candidate.erased_at, locale) })}</p>
        </section>
        <HistoryTab candidateId={candidate.id} rubric={rubric} refreshKey={historyKey} />
      </>
    );
  }
  const profile = candidate.extracted_profile;
  const analysis = candidate.interview_analysis;
  const ev = candidate.evaluation;
  const warnings = profile?.warnings.length ?? 0;
  const checks = analysis?.transcript_segments.filter((s) => s.uncertainty_reasons?.length).length ?? 0;
  const component = (cid) => ev?.components.find((c) => c.component_id === cid);
  const scoreOf = (cid) => (component(cid)?.status === "complete" ? component(cid).score : null);
  const cvScore = scoreOf("cv");
  const ivScore = scoreOf("interview");
  const finalNote = !ev ? t("list.notScored")
    : ev.final_status === "missing_component" ? t("list.cvOnly")
      : ev.final_status === "incomplete" ? t("list.incomplete") : null;

  const showEvidence = (criterionId, componentId) => {
    if (componentId === "interview") {
      const obs = analysis?.rubric_observations.find((o) => o.criterion_id === criterionId);
      setTab("interview");
      if (obs) setJump({ time: obs.timestamp_start, n: Date.now() });
      return;
    }
    setTab("cv");
    setSelected(null);
    setFocusSection({ section: CV_EVIDENCE_SECTION[criterionId], n: Date.now() });
  };

  const tabs = [
    ["cv", t("detail.tab.cv"), warnings ? t("list.warnings", { n: warnings }) : null, "warn"],
    ["interview", t("detail.tab.interview"), checks ? t("list.checks", { n: checks }) : null, "warn"],
    ["scoring", t("detail.tab.scoring"), null],
    ["history", t("detail.tab.history"), null],
  ];

  return (
    <>
      <Link to="/" className="self-start text-sm font-semibold text-ink-600 no-underline">{t("common.back")}</Link>

      <section className="card flex flex-wrap items-center justify-between gap-6 p-6">
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-display text-[30px] font-semibold tracking-[-0.01em]">{candidate.anonymized_code}</h1>
            <StatusPill status={candidate.status} />
            {(warnings > 0 || checks > 0) && (
              <span className="pill bg-warn-bg font-bold text-warn">
                {[warnings && t("list.warnings", { n: warnings }), checks && t("list.checks", { n: checks })].filter(Boolean).join(" · ")}
              </span>
            )}
          </div>
          <span className="text-sm text-ink-600">
            {t("detail.meta", { reader: readerName(profile?.extractor, t), version: ev?.model_version ?? rubric.version })}
          </span>
        </div>
        <div className="flex flex-wrap gap-3">
          <ScoreBox label={t("list.col.cv")} value={formatScore(cvScore, locale)} />
          <ScoreBox label={t("list.col.interview")} value={analysis || ivScore != null ? formatScore(ivScore, locale) : t("list.noInterview")} />
          <ScoreBox dark label={t("list.col.final")}
            value={ev?.final_status === "complete" ? formatScore(ev.total_indicative_score, locale) : "—"} note={finalNote} />
        </div>
      </section>

      <div role="tablist" aria-label={t("detail.tabs")} className="flex flex-wrap gap-1 border-b border-line-strong">
        {tabs.map(([key, label, badge]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`-mb-px inline-flex h-12 items-center gap-2 border-b-[3px] px-[18px] text-[15px] font-semibold ${
              tab === key ? "border-brand text-ink" : "border-transparent text-ink-600 hover:text-ink"}`}>
            {label}
            {badge && <span className="rounded-full bg-warn-bg px-2 py-0.5 text-xs font-bold text-warn">{badge}</span>}
          </button>
        ))}
      </div>

      <div role="tabpanel">
        {tab === "cv" && <CvTab candidate={candidate} selected={selected} onSelect={setSelected} focusSection={focusSection} />}
        {tab === "interview" && (
          <InterviewTab candidate={candidate} rubric={rubric} isReviewer={isReviewer} jump={jump} onChanged={load} />
        )}
        {tab === "scoring" && (
          <ScoringTab candidate={candidate} rubric={rubric} isReviewer={isReviewer} onChanged={load} onEvidence={showEvidence} />
        )}
        {tab === "history" && <HistoryTab candidateId={candidate.id} rubric={rubric} refreshKey={historyKey} />}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-ink-600">{t("app.advisory")}</p>
        {isReviewer && (
          <button type="button" onClick={() => setErasing(true)}
            className="inline-flex h-9 items-center rounded-lg border border-warn-line bg-white px-3.5 text-[13px] font-semibold text-warn hover:bg-warn-soft">
            {t("erase.button")}
          </button>
        )}
      </div>
      {erasing && <EraseModal candidate={candidate} onClose={() => setErasing(false)} onErased={() => { setErasing(false); load(); }} />}
    </>
  );
}
