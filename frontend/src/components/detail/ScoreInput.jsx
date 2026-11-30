import { useI18n } from "../../i18n.jsx";

/** 0-100 score entry (number + slider) with an explicit "not verified" choice (never zero). */
export default function ScoreInput({ id, value, nv, onValue, onNv, disabled, compact }) {
  const { t } = useI18n();
  const num = value === "" ? 0 : Number(value);
  return (
    <div className={`flex flex-wrap items-center gap-3 ${compact ? "" : "py-1"}`}>
      <input id={id} type="number" inputMode="numeric" min={0} max={100} step={1} value={nv ? "" : value}
        disabled={disabled || nv} placeholder="0–100" aria-label={t("score.input")}
        onChange={(e) => onValue(e.target.value === "" ? "" : String(Math.max(0, Math.min(100, Math.round(Number(e.target.value))))))}
        className="field h-10 w-[84px] text-center tabular-nums disabled:bg-line-faint" />
      <input type="range" min={0} max={100} step={1} value={num} disabled={disabled || nv} aria-hidden="true" tabIndex={-1}
        onChange={(e) => onValue(e.target.value)} className="h-6 w-[140px] accent-brand disabled:opacity-40" />
      <label className="flex cursor-pointer items-center gap-2 text-[13px] font-medium text-ink-700">
        <input type="checkbox" checked={nv} disabled={disabled} onChange={(e) => onNv(e.target.checked)} className="h-4 w-4 accent-brand" />
        {t("status.not_verified")}
      </label>
    </div>
  );
}
