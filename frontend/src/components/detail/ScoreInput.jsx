import { useI18n } from "../../i18n.jsx";

/** 0-100 score entry (number + slider) with an explicit "not verified" choice (never zero).
 *  When the rubric gives the criterion an absence policy, a third choice lets the reviewer confirm
 *  that the section is not in the CV (the engine then uses the rubric's absent score). */
export default function ScoreInput({ id, value, nv, onValue, onNv, disabled, compact, absence, absent = false, onAbsent }) {
  const { t } = useI18n();
  const num = value === "" ? 0 : Number(value);
  const locked = disabled || nv || absent;
  return (
    <div className={`flex flex-wrap items-center gap-3 ${compact ? "" : "py-1"}`}>
      <input id={id} type="number" inputMode="numeric" min={0} max={100} step={1} value={nv || absent ? "" : value}
        disabled={locked} placeholder="0–100" aria-label={t("score.input")}
        onChange={(e) => onValue(e.target.value === "" ? "" : String(Math.max(0, Math.min(100, Math.round(Number(e.target.value))))))}
        className="field h-10 w-[84px] text-center tabular-nums disabled:bg-line-faint" />
      <input type="range" min={0} max={100} step={1} value={num} disabled={locked} aria-hidden="true" tabIndex={-1}
        onChange={(e) => onValue(e.target.value)} className="h-6 w-[140px] accent-brand disabled:opacity-40" />
      <label className="flex cursor-pointer items-center gap-2 text-[13px] font-medium text-ink-700">
        <input type="checkbox" checked={nv} disabled={disabled}
          onChange={(e) => { onNv(e.target.checked); if (e.target.checked && absent) onAbsent?.(false); }}
          className="h-4 w-4 accent-brand" />
        {t("status.not_verified")}
      </label>
      {absence && (
        <label className="flex cursor-pointer items-center gap-2 text-[13px] font-medium text-ink-700">
          <input type="checkbox" checked={absent} disabled={disabled}
            onChange={(e) => { onAbsent(e.target.checked); if (e.target.checked && nv) onNv(false); }}
            className="h-4 w-4 accent-brand" />
          {t("absence.checkbox")}
        </label>
      )}
    </div>
  );
}
