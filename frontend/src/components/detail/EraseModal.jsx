import { useEffect, useRef, useState } from "react";
import { eraseCandidate } from "../../api.js";
import { useI18n } from "../../i18n.jsx";
import { MIN_REASON } from "./OverrideModal.jsx";

/** KVKK erasure (DELETE /candidates/{id}): the reviewer types the code again and gives a reason. */
export default function EraseModal({ candidate, onClose, onErased }) {
  const { t } = useI18n();
  const [code, setCode] = useState("");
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

  const codeOk = code.trim() === candidate.anonymized_code;
  const reasonOk = reason.trim().length >= MIN_REASON;

  const erase = async () => {
    setBusy(true); setError(null);
    try {
      await eraseCandidate(candidate.id, { anonymized_code: code.trim(), reason: reason.trim() });
      onErased();
    } catch (err) { setError(err.message); setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/60 px-4 pb-4 pt-[10vh]" onClick={onClose}>
      <div ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="erase-title" onClick={(e) => e.stopPropagation()}
        className="flex w-full max-w-[600px] flex-col gap-5 rounded-2xl bg-white p-7 shadow-[0_24px_48px_rgba(16,24,40,0.24)] outline-none">
        <h2 id="erase-title" className="font-display text-[22px] font-semibold">{t("erase.title")}</h2>
        <div className="flex flex-col gap-2 rounded-[10px] border border-warn-line bg-warn-soft px-4 py-3 text-[13px] leading-relaxed text-ink-800">
          <strong>{t("erase.intro")}</strong>
          <span>{t("erase.deleted")}</span>
          <span>{t("erase.kept")}</span>
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="erase-code" className="text-sm font-semibold">{t("erase.confirm", { code: candidate.anonymized_code })}</label>
          <input id="erase-code" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off"
            placeholder={candidate.anonymized_code} className="field" />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="erase-reason" className="text-sm font-semibold">{t("erase.reason")} <span className="text-xs text-warn">{t("new.required")}</span></label>
          <textarea id="erase-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("erase.reasonPlaceholder")}
            className="resize-y rounded-[10px] border border-line-strong p-3 text-sm leading-normal" />
          <span className={`text-xs ${reasonOk || !reason ? "text-ink-600" : "text-warn"}`}>
            {reasonOk || !reason ? t("erase.reasonHint") : t("ov.reasonShort", { n: reason.trim().length, min: MIN_REASON })}
          </span>
        </div>
        {error && <p role="alert" className="text-sm font-semibold text-warn">{error}</p>}
        <div className="flex justify-end gap-3">
          <button type="button" onClick={onClose} className="btn-secondary">{t("new.cancel")}</button>
          <button type="button" onClick={erase} disabled={!codeOk || !reasonOk || busy}
            className="inline-flex h-11 items-center justify-center rounded-[10px] bg-warn px-[18px] text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-line-strong disabled:text-ink-700">
            {t("erase.submit")}
          </button>
        </div>
      </div>
    </div>
  );
}
