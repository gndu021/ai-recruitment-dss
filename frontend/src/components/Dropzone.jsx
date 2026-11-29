import { useId, useRef, useState } from "react";
import { useI18n } from "../i18n.jsx";

const kb = (bytes, locale) =>
  bytes >= 1024 * 1024
    ? `${new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(bytes / 1024 / 1024)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;

/** File picker with drag and drop. Shows the chosen file with a remove button. */
export default function Dropzone({ file, onFile, accept, title, hint, buttonLabel, icon, tone = "brand", disabled }) {
  const { t, locale } = useI18n();
  const inputId = useId();
  const inputRef = useRef(null);
  const [over, setOver] = useState(false);

  const pick = (files) => { if (!disabled && files && files[0]) onFile(files[0]); };
  const ext = file ? (file.name.split(".").pop() || "").toUpperCase().slice(0, 4) : "";

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files); }}
        className={`flex flex-wrap items-center gap-4 rounded-xl border-2 border-dashed p-6 ${
          over ? "border-brand bg-brand-50" : tone === "brand" ? "border-brand-light bg-brand-25" : "border-line-strong bg-white"
        } ${disabled ? "opacity-60" : ""}`}>
        <div className={`flex h-12 w-12 flex-none items-center justify-center rounded-xl ${
          tone === "brand" ? "bg-brand-50 text-brand" : "bg-line-faint text-ink-700"}`}>{icon}</div>
        <div className="flex flex-[1_1_220px] flex-col gap-1">
          <span className="text-[15px] font-semibold">{title}</span>
          <span className="text-[13px] text-ink-600">{hint}</span>
        </div>
        <label htmlFor={inputId}
          className={`inline-flex h-11 cursor-pointer items-center rounded-[10px] border bg-white px-[18px] text-sm font-semibold ${
            tone === "brand" ? "border-brand text-brand-dark" : "border-line-strong text-ink"} ${disabled ? "pointer-events-none" : ""}`}>
          {buttonLabel}
        </label>
        <input id={inputId} ref={inputRef} type="file" accept={accept} disabled={disabled} className="sr-only-label"
          onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
      </div>
      {file && (
        <div className="flex items-center gap-3 rounded-[10px] border border-line px-3.5 py-3">
          <span className="flex h-9 w-9 flex-none items-center justify-center rounded-lg bg-line-faint text-[10px] font-bold text-ink-600">{ext}</span>
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="truncate text-sm font-semibold">{file.name}</span>
            <span className="text-xs text-ink-600">{kb(file.size, locale)}</span>
          </div>
          {!disabled && (
            <button type="button" aria-label={t("new.remove")} onClick={() => onFile(null)}
              className="flex h-11 w-11 items-center justify-center rounded-lg text-ink-600 hover:bg-line-faint">
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4"
                strokeLinecap="round"><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
