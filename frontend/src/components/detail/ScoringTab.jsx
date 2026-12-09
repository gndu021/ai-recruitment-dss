import { useEffect, useMemo, useState } from "react";
import { scoreCandidate, simulateScore } from "../../api.js";
import { bandFor, componentName, criterionName } from "../../criteria.js";
import { formatScore, formatWeight } from "../../format.js";
import { useI18n } from "../../i18n.jsx";
import OverrideModal, { ABSENT, AbsenceHint } from "./OverrideModal.jsx";
import ScoreInput from "./ScoreInput.jsx";

const blank = () => ({ value: "", nv: false, absent: false });
const entryDone = (e) => e.nv || e.absent || (e.value !== "" && Number(e.value) >= 0 && Number(e.value) <= 100);
const entryTouched = (e) => e.nv || e.absent || e.value !== "";
const entryScore = (e) => (e.absent ? ABSENT : e.nv ? null : Number(e.value));
/** Reviewer input behind a stored criterion score: number, null or ABSENT. */
const ratingValue = (cs) => (cs.status === "confirmed_absent" ? ABSENT : cs.human_final_score);

/** Component score, or "incomplete" when a criterion is not verified (the partial sum would mislead). */
function compScore(comp, t, locale) {
  if (!comp) return "—";
  if (comp.status === "missing") return t("score.notAssessed");
  if (comp.status === "incomplete") return t("score.incompleteShort");
  return formatScore(comp.score, locale);
}

export function BandText({ criterion, componentId, score }) {
  const { t, lang, locale } = useI18n();
  if (score === ABSENT) return <AbsenceHint policy={criterion.absence_policy} t={t} locale={locale} />;
  if (score === null) return <span className="text-[13px] text-ink-700">{t("score.nvHint")}</span>;
  const band = bandFor(criterion, componentId, score, lang);
  if (!band) return <span className="text-[13px] text-ink-600">{t("score.enter")}</span>;
  return (
    <span className="flex flex-col">
      <span className="text-xs font-bold text-ink-700">{band.range[0]}–{band.range[1]} · {band.label}</span>
      <span className="text-[13px] leading-normal text-ink-600">{band.description}</span>
    </span>
  );
}

function Summary({ result, rubric }) {
  const { t, locale } = useI18n();
  const w = (id) => formatWeight(rubric.components.find((c) => c.id === id)?.weight ?? 0, locale);
  const comp = (id) => result?.components.find((c) => c.component_id === id);
  const s = (id) => (comp(id) ? compScore(comp(id), t, locale) : "—");
  const status = result?.final_status;
  return (
    <section aria-labelledby="calc" className="card flex flex-wrap items-center gap-6 p-6">
      <div className="flex flex-[1_1_360px] flex-col gap-2">
        <h2 id="calc" className="font-display text-lg font-semibold">{t("score.calcTitle")}</h2>
        <span className="text-[13px] leading-relaxed text-ink-600">{t("score.calcText", { cv: w("cv"), iv: w("interview") })}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2.5 text-[15px] tabular-nums">
        <span className="rounded-[10px] bg-line-faint px-3.5 py-2.5"><strong>{w("cv")}</strong> × {s("cv")}</span>
        <span aria-hidden="true">+</span>
        <span className="rounded-[10px] bg-line-faint px-3.5 py-2.5"><strong>{w("interview")}</strong> × {s("interview")}</span>
        <span aria-hidden="true">=</span>
        <span className="rounded-[10px] bg-ink px-4 py-2.5 text-lg font-bold text-white">
          {status === "complete" ? formatScore(result.total_indicative_score, locale) : "—"}
        </span>
      </div>
      {result && status !== "complete" && (
        <p className="basis-full rounded-[10px] border border-dashed border-ink-400 px-3.5 py-2.5 text-[13px] text-ink-700">
          {status === "missing_component" ? t("score.missingComponent") : t("score.incomplete")}
        </p>
      )}
    </section>
  );
}

/** Entry form. Locked components (already scored under this model) can only change via override. */
function ScoreForm({ candidate, rubric, locked, initial, onSaved, onEvidence, onCancel }) {
  const { t, lang, locale } = useI18n();
  const hasInterview = !!candidate.interview_analysis;
  const [values, setValues] = useState(initial);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const setEntry = (cid, crit, patch) =>
    setValues((v) => ({ ...v, [cid]: { ...v[cid], [crit]: { ...v[cid][crit], ...patch } } }));

  const status = (comp) => {
    const entries = comp.criteria.map((c) => values[comp.id][c.id]);
    return { done: entries.every(entryDone), touched: entries.some(entryTouched) };
  };
  const ratingsOf = (comp) => Object.fromEntries(comp.criteria.map((c) => [c.id, entryScore(values[comp.id][c.id])]));

  const completeRatings = useMemo(() => Object.fromEntries(
    rubric.components.filter((comp) => status(comp).done).map((comp) => [comp.id, ratingsOf(comp)])), [values]); // eslint-disable-line react-hooks/exhaustive-deps

  // Live preview from the scoring engine itself (stateless /scoring/simulate); nothing is stored.
  useEffect(() => {
    if (!completeRatings.cv) { setPreview(null); return undefined; }
    const timer = setTimeout(() => simulateScore({ ratings: completeRatings }).then(setPreview).catch(() => setPreview(null)), 300);
    return () => clearTimeout(timer);
  }, [completeRatings]);

  const cv = rubric.components.find((c) => c.id === "cv");
  const iv = rubric.components.find((c) => c.id === "interview");
  const ivStatus = iv ? status(iv) : { done: false, touched: false };
  const problem = !status(cv).done ? t("score.fillCv")
    : ivStatus.touched && !ivStatus.done ? t("score.fillInterview") : null;

  const save = async () => {
    setBusy(true); setError(null);
    try {
      await scoreCandidate(candidate.id, completeRatings);
      onSaved();
    } catch (err) { setError(err.message); setBusy(false); }
  };

  return (
    <div className="flex flex-col gap-5">
      <Summary result={preview} rubric={rubric} />
      {rubric.components.map((comp) => {
        const disabledComp = locked.includes(comp.id) || (comp.id === "interview" && !hasInterview);
        const compPreview = preview?.components.find((c) => c.component_id === comp.id);
        return (
          <section key={comp.id} className="card flex flex-col">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-6 py-[18px]">
              <h2 className="font-display text-lg font-semibold">
                {t("score.componentTitle", { name: componentName(comp, lang), n: comp.criteria.length, w: formatWeight(comp.weight, locale) })}
              </h2>
              <span className="text-sm font-semibold">{t("score.componentScore")}:{" "}
                <span className="font-display text-lg">{compScore(compPreview, t, locale)}</span></span>
            </div>
            {comp.id === "interview" && !hasInterview && (
              <p className="mx-6 mt-4 rounded-[10px] border border-dashed border-ink-400 px-3.5 py-2.5 text-[13px] text-ink-700">{t("score.noInterview")}</p>
            )}
            {locked.includes(comp.id) && (
              <p className="mx-6 mt-4 rounded-[10px] bg-line-faint px-3.5 py-2.5 text-[13px] text-ink-700">{t("score.lockedComponent")}</p>
            )}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[980px] border-collapse text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                    <th scope="col" className="px-6 py-3 font-semibold">{t("score.col.criterion")}</th>
                    <th scope="col" className="p-3 text-right font-semibold">{t("score.col.weight")}</th>
                    <th scope="col" className="p-3 font-semibold">{t("score.col.score")}</th>
                    <th scope="col" className="p-3 font-semibold">{t("score.col.band")}</th>
                    <th scope="col" className="px-6 py-3 font-semibold">{t("score.col.evidence")}</th>
                  </tr>
                </thead>
                <tbody>
                  {comp.criteria.map((c) => {
                    const e = values[comp.id][c.id];
                    return (
                      <tr key={c.id} className="border-t border-line-soft align-top">
                        <td className="px-6 py-3.5 font-semibold">{criterionName(c, lang)}</td>
                        <td className="px-3 py-3.5 text-right tabular-nums">{formatWeight(c.weight, locale)}</td>
                        <td className="px-3 py-2">
                          <ScoreInput id={`s-${c.id}`} value={e.value} nv={e.nv} disabled={disabledComp} compact
                            onValue={(v) => setEntry(comp.id, c.id, { value: v })} onNv={(nv) => setEntry(comp.id, c.id, { nv })}
                            absence={c.absence_policy} absent={e.absent} onAbsent={(absent) => setEntry(comp.id, c.id, { absent })} />
                        </td>
                        <td className="max-w-[320px] px-3 py-3.5">
                          {entryTouched(e) ? <BandText criterion={c} componentId={comp.id} score={entryScore(e)} />
                            : <span className="text-[13px] text-ink-600">{t("score.enter")}</span>}
                        </td>
                        <td className="px-6 py-3.5">
                          {!(comp.id === "interview" && !hasInterview) && (
                            <button type="button" onClick={() => onEvidence(c.id, comp.id)}
                              className="min-h-8 text-left text-[13px] font-semibold text-brand hover:text-brand-dark">
                              {comp.id === "cv" ? t("score.evidenceCv") : t("score.evidenceIv")} →
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        );
      })}
      {error && <p role="alert" className="text-sm font-semibold text-warn">{error}</p>}
      <div className="flex flex-wrap items-center justify-end gap-3">
        <span className="mr-auto text-[13px] text-ink-600">{problem || t("score.saveHint")}</span>
        {onCancel && <button type="button" onClick={onCancel} className="btn-secondary">{t("new.cancel")}</button>}
        <button type="button" onClick={save} disabled={!!problem || busy} className="btn-primary">{t("score.save")}</button>
      </div>
    </div>
  );
}

function ScoreTable({ candidate, rubric, canOverride, onOverride, onEvidence }) {
  const { t, lang, locale } = useI18n();
  const ev = candidate.evaluation;
  return (
    <>
      {ev.components.map((comp) => {
        const meta = rubric.components.find((c) => c.id === comp.component_id) || { id: comp.component_id, name: comp.component_id, criteria: [] };
        return (
          <section key={comp.component_id} className="card flex flex-col">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-6 py-[18px]">
              <h2 className="font-display text-lg font-semibold">
                {t("score.componentTitle", { name: componentName(meta, lang), n: comp.criterion_scores.length, w: formatWeight(comp.weight, locale) })}
              </h2>
              <span className="text-sm font-semibold">{t("score.componentScore")}:{" "}
                <span className="font-display text-lg">{compScore(comp, t, locale)}</span></span>
            </div>
            {comp.status === "missing" ? (
              <p className="px-6 py-4 text-[13px] text-ink-700">{t("score.componentMissing")}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1000px] border-collapse text-sm">
                  <thead>
                    <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                      <th scope="col" className="px-6 py-3 font-semibold">{t("score.col.criterion")}</th>
                      <th scope="col" className="p-3 text-right font-semibold">{t("score.col.weight")}</th>
                      <th scope="col" className="p-3 font-semibold">{t("score.col.score")}</th>
                      <th scope="col" className="p-3 font-semibold">{t("score.col.band")}</th>
                      <th scope="col" className="p-3 text-right font-semibold">{t("score.col.contribution")}</th>
                      <th scope="col" className="p-3 font-semibold">{t("score.col.evidence")}</th>
                      <th scope="col" className="px-6 py-3"><span className="sr-only-label">{t("ov.title")}</span></th>
                    </tr>
                  </thead>
                  <tbody>
                    {comp.criterion_scores.map((cs) => {
                      const crit = meta.criteria.find((c) => c.id === cs.criterion_id) || { id: cs.criterion_id, name: cs.criterion_id, scoring_rules: [] };
                      const nv = cs.human_final_score == null;
                      const absent = cs.status === "confirmed_absent";
                      return (
                        <tr key={cs.criterion_id} className="border-t border-line-soft align-top">
                          <td className="px-6 py-3.5 font-semibold">
                            {criterionName(crit, lang)}
                            {cs.override && (
                              <span className="mt-1 block text-xs font-semibold text-brand-dark">
                                {t("score.corrected", { prev: cs.override.previous_score === ABSENT ? t("absence.label")
                                  : cs.override.previous_score ?? t("status.not_verified") })}
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-3.5 text-right tabular-nums">{formatWeight(cs.weight, locale)}</td>
                          <td className="px-3 py-3.5">
                            {nv ? <span className="rounded-md border border-dashed border-ink-400 px-2 py-[3px] text-xs font-bold text-ink-700">{t("status.not_verified")}</span>
                              : <div className="flex items-center gap-2">
                                  <span className="font-bold tabular-nums">{cs.human_final_score}</span>
                                  {absent ? <span className="whitespace-nowrap rounded-md bg-line-faint px-2 py-[3px] text-xs font-bold text-ink-700">{t("absence.label")}</span>
                                    : <span aria-hidden="true" className="h-1.5 w-16 overflow-hidden rounded bg-line-soft">
                                        <span className="block h-full bg-brand" style={{ width: `${cs.human_final_score}%` }} /></span>}
                                </div>}
                          </td>
                          <td className="max-w-[300px] px-3 py-3.5"><BandText criterion={crit} componentId={comp.component_id} score={ratingValue(cs)} /></td>
                          <td className="px-3 py-3.5 text-right font-semibold tabular-nums">{formatScore(cs.weighted_contribution, locale)}</td>
                          <td className="px-3 py-3.5">
                            <button type="button" onClick={() => onEvidence(cs.criterion_id, comp.component_id)}
                              className="min-h-8 text-left text-[13px] font-semibold text-brand hover:text-brand-dark">
                              {comp.component_id === "cv" ? t("score.evidenceCv") : t("score.evidenceIv")} →
                            </button>
                          </td>
                          <td className="px-6 py-3.5 text-right">
                            {canOverride && (
                              <button type="button" onClick={() => onOverride(meta, crit, ratingValue(cs))}
                                className="h-9 whitespace-nowrap rounded-lg border border-line-strong bg-white px-3.5 text-[13px] font-semibold hover:bg-line-faint">
                                {t("ov.title")}
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        );
      })}
    </>
  );
}

export default function ScoringTab({ candidate, rubric, isReviewer, onChanged, onEvidence }) {
  const { t } = useI18n();
  const ev = candidate.evaluation;
  const sameModel = !!ev && ev.rubric_id === rubric.id;
  const ivMissing = sameModel && ev.components.find((c) => c.component_id === "interview")?.status === "missing";
  const [adding, setAdding] = useState(false);
  const [override, setOverride] = useState(null);

  // Form values: blank, or prefilled from an earlier evaluation (e.g. under an older model version).
  const initial = () => Object.fromEntries(rubric.components.map((comp) => [comp.id, Object.fromEntries(comp.criteria.map((c) => {
    const old = ev?.components.find((x) => x.component_id === comp.id);
    const cs = old?.status !== "missing" ? old?.criterion_scores.find((x) => x.criterion_id === c.id) : null;
    if (!cs) return [c.id, blank()];
    // A confirmation is carried over only if the active rubric still allows it for this criterion.
    if (cs.status === "confirmed_absent") return [c.id, c.absence_policy ? { value: "", nv: false, absent: true } : blank()];
    return [c.id, { value: cs.human_final_score == null ? "" : String(cs.human_final_score), nv: cs.human_final_score == null, absent: false }];
  }))]));

  const saved = () => { setAdding(false); setOverride(null); onChanged(); };

  if (!ev || !sameModel) {
    if (!isReviewer) return <section className="card p-6 text-sm text-ink-600">{t("score.notYet")}</section>;
    return (
      <div className="flex flex-col gap-5">
        {ev && !sameModel && (
          <p className="rounded-[10px] border border-warn-line bg-warn-soft px-4 py-3 text-[13px] text-ink-800">
            {t("score.oldModel", { old: ev.model_version, active: rubric.version })}
          </p>
        )}
        {!ev && <p className="rounded-[10px] bg-brand-25 px-4 py-3 text-[13px] text-ink-800">{t("score.firstTime")}</p>}
        <ScoreForm candidate={candidate} rubric={rubric} locked={[]} initial={initial()} onSaved={saved} onEvidence={onEvidence} />
      </div>
    );
  }

  if (adding) {
    return (
      <ScoreForm candidate={candidate} rubric={rubric} initial={initial()} onSaved={saved} onEvidence={onEvidence} onCancel={() => setAdding(false)}
        locked={ev.components.filter((c) => c.status !== "missing").map((c) => c.component_id)} />
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <Summary result={ev} rubric={rubric} />
      {isReviewer && ivMissing && candidate.interview_analysis && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-brand-light bg-brand-25 px-6 py-4">
          <span className="text-sm text-ink-800">{t("score.addInterviewText")}</span>
          <button type="button" onClick={() => setAdding(true)} className="btn-primary">{t("score.addInterview")}</button>
        </div>
      )}
      <ScoreTable candidate={candidate} rubric={rubric} canOverride={isReviewer} onEvidence={onEvidence}
        onOverride={(component, criterion, current) => setOverride({ component, criterion, current })} />
      {override && (
        <OverrideModal candidateId={candidate.id} component={override.component} criterion={override.criterion}
          current={override.current} onClose={() => setOverride(null)} onSaved={saved} />
      )}
    </div>
  );
}
