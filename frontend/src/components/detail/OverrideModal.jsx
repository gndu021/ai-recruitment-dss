import { useEffect, useRef, useState } from "react";
import { overrideScore } from "../../api.js";
import { bandFor, criterionName } from "../../criteria.js";
import { formatScore } from "../../format.js";
import { useI18n } from "../../i18n.jsx";
import ScoreInput from "./ScoreInput.jsx";

export const ABSENT = "confirmed_absent";

export const MIN_REASON = 15;

/** What a confirmed absence means (score from the rubric) and whether the IE team approved the rule. */
export function AbsenceHint({ policy, t, locale }) {
  return (
    <span className="flex flex-col gap-1 text-[13px] leading-normal text-ink-700">
      <span>{t("absence.hint", { score: formatScore(policy?.absent_score ?? 0, locale) })}</span>
      {policy?.status === "pending_ie_approval" && (
        <span className="w-fit rounded-md bg-warn-bg px-2 py-[2px] text-xs font-bold text-warn">{t("absence.pending")}</span>
      )}
    </span>
  );
}

/** Reviewer changes one criterion score with a mandatory reason (PATCH /override).
 *  `current` is a number, null (not verified) or ABSENT (confirmed not in CV). */
export default function OverrideModal({ candidateId, component, criterion, current, onClose, onSaved }) {
  const { t, lang, locale } = useI18n();
  const policy = criterion.absence_policy;
  const [value, setValue] = useState(current == null || current === ABSENT ? "" : String(current));
  const [nv, setNv] = useState(current == null);
  const [absent, setAbsent] = useState(current === ABSENT);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const dialogRef = useRef(null);

  useEffect(() => {
    dialogRef.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const score = nv ? null : value === "" ? undefined : Number(value);
  const validScore = nv || absent || (score !== undefined && score >= 0 && score <= 100);
  const next = absent ? ABSENT : nv ? null : score;
  const changed = next !== current;
  const reasonOk = reason.trim().length >= MIN_REASON;
  const canSave = validScore && changed && reasonOk && !busy;
  const band = bandFor(criterion, component.id, score, lang);

  const save = async () => {
    setBusy(true); setError(null);
    try {
      await overrideScore(candidateId, { component_id: component.id, criterion_id: criterion.id,
        human_final_score: next, reason: reason.trim() });
      onSaved();
    } catch (err) {
      setError(err.message); setBusy(false);
    }
  };

  const hint = !changed ? t("ov.pickDifferent") : !reasonOk ? t("ov.reasonShort", { n: reason.trim().length, min: MIN_REASON }) : t("ov.ready");
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/60 px-4 pb-4 pt-[12vh]" onClick={onClose}>
      <div ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="ov-title" onClick={(e) => e.stopPropagation()}
        className="flex w-full max-w-[560px] flex-col gap-5 rounded-2xl bg-white p-7 shadow-[0_24px_48px_rgba(16,24,40,0.24)] outline-none">
        <div className="flex items-start justify-between gap-3">
          <div className="flex flex-col gap-1">
            <h2 id="ov-title" className="font-display text-[22px] font-semibold">{t("ov.title")}</h2>
            <span className="text-sm text-ink-600">
              {criterionName(criterion, lang)} · {t("ov.current")}: {current == null ? t("status.not_verified") : current === ABSENT ? t("absence.label") : current}
            </span>
          </div>
          <button type="button" onClick={onClose} aria-label={t("ov.close")}
            className="flex h-11 w-11 items-center justify-center rounded-[10px] bg-line-faint text-ink-700">
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4"
              strokeLinecap="round"><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>
          </button>
        </div>
        <fieldset className="flex flex-col gap-2.5">
          <legend className="pb-2.5 text-sm font-semibold">{t("ov.newScore")}</legend>
          <ScoreInput id="ov-score" value={value} nv={nv} onValue={setValue} onNv={setNv}
            absence={policy} absent={absent} onAbsent={setAbsent} />
          {absent && <AbsenceHint policy={policy} t={t} locale={locale} />}
          {band && !nv && !absent && <span className="text-[13px] leading-normal text-ink-700"><strong>{band.label}:</strong> {band.description}</span>}
          {nv && <span className="text-[13px] leading-normal text-ink-700">{t("score.nvHint")}</span>}
        </fieldset>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="ov-reason" className="text-sm font-semibold">{t("ov.reason")} <span className="text-xs text-warn">{t("new.required")}</span></label>
          <textarea id="ov-reason" rows={4} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("ov.reasonPlaceholder")}
            className="resize-y rounded-[10px] border border-line-strong p-3 text-sm leading-normal" />
          <span className={`text-xs ${reasonOk || !changed ? "text-ink-600" : "text-warn"}`}>{hint}</span>
        </div>
        {error && <p role="alert" className="text-sm font-semibold text-warn">{error}</p>}
        <div className="flex justify-end gap-3">
          <button type="button" onClick={onClose} className="btn-secondary">{t("new.cancel")}</button>
          <button type="button" onClick={save} disabled={!canSave} className="btn-primary">{t("ov.save")}</button>
        </div>
      </div>
    </div>
  );
}
