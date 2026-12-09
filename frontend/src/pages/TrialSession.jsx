import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getActiveRubric, getInterviewMediaUrl, getTrialSession, startTrialSession, submitTrialSession } from "../api.js";
import CvTab from "../components/detail/CvTab.jsx";
import InterviewTab from "../components/detail/InterviewTab.jsx";
import { ABSENT } from "../components/detail/OverrideModal.jsx";
import ScoreInput from "../components/detail/ScoreInput.jsx";
import { BandText } from "../components/detail/ScoringTab.jsx";
import { componentName, criterionName } from "../criteria.js";
import { formatWeight } from "../format.js";
import { useI18n } from "../i18n.jsx";

const blank = () => ({ value: "", nv: false, absent: false });
const done = (e) => e.nv || e.absent || (e.value !== "" && Number(e.value) >= 0 && Number(e.value) <= 100);
const rating = (e) => (e.absent ? ABSENT : e.nv ? null : Number(e.value));

/** Unassisted condition: the raw CV text and the recording, nothing extracted. */
function RawMaterial({ candidate }) {
  const { t } = useI18n();
  const [media, setMedia] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!candidate.has_interview_media) return undefined;
    let url = null;
    getInterviewMediaUrl(candidate.id).then((m) => { url = m.url; setMedia(m); }).catch(() => setFailed(true));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [candidate.id, candidate.has_interview_media]);
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <section className="card flex flex-col gap-3 p-6">
        <h2 className="font-display text-lg font-semibold">{t("trial.cv")}</h2>
        <pre className="max-h-[560px] overflow-auto whitespace-pre-wrap rounded-[10px] bg-line-faint p-4 font-sans text-[13px] leading-relaxed text-ink-800">
          {candidate.cv_text}
        </pre>
      </section>
      <section className="card flex flex-col gap-3 p-6">
        <h2 className="font-display text-lg font-semibold">{t("trial.recording")}</h2>
        {failed && <p className="text-sm text-warn">{t("trial.noMedia")}</p>}
        {media && (media.type?.startsWith("video")
          ? <video src={media.url} controls className="w-full rounded-[10px] bg-ink" />
          : <audio src={media.url} controls className="w-full" />)}
      </section>
    </div>
  );
}

function RatingForm({ rubric, onSubmit, busy }) {
  const { t, lang, locale } = useI18n();
  const [values, setValues] = useState(() => Object.fromEntries(rubric.components.map((comp) =>
    [comp.id, Object.fromEntries(comp.criteria.map((c) => [c.id, blank()]))])));
  const set = (cid, crit, patch) => setValues((v) => ({ ...v, [cid]: { ...v[cid], [crit]: { ...v[cid][crit], ...patch } } }));
  const complete = rubric.components.every((comp) => comp.criteria.every((c) => done(values[comp.id][c.id])));
  const submit = () => {
    if (!window.confirm(t("trial.confirm"))) return;
    onSubmit(Object.fromEntries(rubric.components.map((comp) =>
      [comp.id, Object.fromEntries(comp.criteria.map((c) => [c.id, rating(values[comp.id][c.id])]))])));
  };
  return (
    <section className="card flex flex-col gap-4 p-6">
      <div className="flex flex-col gap-1">
        <h2 className="font-display text-lg font-semibold">{t("trial.rate")}</h2>
        <span className="text-[13px] text-ink-600">{t("trial.rateHint")}</span>
      </div>
      {rubric.components.map((comp) => (
        <div key={comp.id} className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{componentName(comp, lang)} · {formatWeight(comp.weight, locale)}</h3>
          {comp.criteria.map((c) => {
            const e = values[comp.id][c.id];
            return (
              <div key={c.id} className="grid gap-3 border-t border-line-soft py-3 md:grid-cols-[220px_auto_1fr] md:items-start">
                <span className="text-sm font-semibold">{criterionName(c, lang)}</span>
                <ScoreInput id={`t-${c.id}`} value={e.value} nv={e.nv} compact
                  onValue={(v) => set(comp.id, c.id, { value: v })} onNv={(nv) => set(comp.id, c.id, { nv })}
                  absence={c.absence_policy} absent={e.absent} onAbsent={(absent) => set(comp.id, c.id, { absent })} />
                {(e.value !== "" || e.nv || e.absent)
                  ? <BandText criterion={c} componentId={comp.id} score={rating(e)} />
                  : <span />}
              </div>
            );
          })}
        </div>
      ))}
      <div className="flex flex-wrap items-center justify-end gap-3">
        {!complete && <span className="mr-auto text-[13px] text-ink-600">{t("trial.fillAll")}</span>}
        <button type="button" onClick={submit} disabled={!complete || busy} className="btn-primary">{t("trial.submit")}</button>
      </div>
    </section>
  );
}

/** One study session: start (clock), review in the assigned condition, rate, submit. */
export default function TrialSession() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { t } = useI18n();
  const [session, setSession] = useState(null);
  const [rubric, setRubric] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("cv");
  const [selected, setSelected] = useState(null);

  const load = useCallback(() => Promise.all([getTrialSession(id), getActiveRubric()])
    .then(([s, r]) => { setSession(s); setRubric(r); }).catch((e) => setError(e.message)), [id]);
  useEffect(() => { load(); }, [load]);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!session || !rubric) return <p className="text-ink-600">{t("common.loading")}</p>;

  const start = async () => { setBusy(true); try { await startTrialSession(id); await load(); } catch (e) { setError(e.message); } setBusy(false); };
  const submit = async (ratings) => {
    setBusy(true);
    try { await submitTrialSession(id, ratings); navigate("/trial"); } catch (e) { setError(e.message); setBusy(false); }
  };
  const c = session.candidate;

  return (
    <>
      <Link to="/trial" className="self-start text-sm font-semibold text-ink-600 no-underline">{t("trial.back")}</Link>
      <section className="card flex flex-wrap items-center justify-between gap-4 p-6">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-[26px] font-semibold">{session.position}. {session.anonymized_code}</h1>
          <span className="text-sm text-ink-600">{t(`trial.mode.${session.condition}`)}</span>
        </div>
        {session.status === "not_started" && (
          <button type="button" onClick={start} disabled={busy} className="btn-primary">{t("trial.start")}</button>
        )}
      </section>

      {session.status === "not_started" && <p className="card p-6 text-sm text-ink-700">{t("trial.ready")}</p>}
      {session.status === "submitted" && <p className="card p-6 text-sm text-ink-700">{t("trial.thanks")}</p>}

      {session.status === "in_progress" && (
        <>
          {session.condition === "unassisted" ? <RawMaterial candidate={c} /> : (
            <>
              <div role="tablist" className="flex gap-1 border-b border-line-strong">
                {["cv", "interview"].map((key) => (
                  <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
                    className={`-mb-px h-12 border-b-[3px] px-[18px] text-[15px] font-semibold ${
                      tab === key ? "border-brand text-ink" : "border-transparent text-ink-600 hover:text-ink"}`}>
                    {t(key === "cv" ? "detail.tab.cv" : "detail.tab.interview")}
                  </button>
                ))}
              </div>
              {tab === "cv" ? <CvTab candidate={c} selected={selected} onSelect={setSelected} focusSection={null} />
                : <InterviewTab candidate={c} rubric={rubric} isReviewer={false} jump={null} onChanged={load} />}
            </>
          )}
          <RatingForm rubric={rubric} onSubmit={submit} busy={busy} />
        </>
      )}
      <p className="text-xs text-ink-600">{t("trial.note")}</p>
    </>
  );
}
