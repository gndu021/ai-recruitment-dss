import { useI18n } from "../i18n.jsx";

export default function LangSwitch({ dark = false }) {
  const { lang, setLang, t } = useI18n();
  const base = "h-10 min-w-[44px] px-3 text-[13px] font-semibold";
  const on = dark ? "bg-white text-ink" : "bg-ink text-white";
  const off = dark ? "bg-transparent text-line-strong" : "bg-white text-ink-700";
  return (
    <div role="group" aria-label={t("nav.language")}
      className={`flex overflow-hidden rounded-[10px] border ${dark ? "border-ink-600" : "border-line-strong"}`}>
      {["tr", "en"].map((code) => (
        <button key={code} type="button" aria-pressed={lang === code} onClick={() => setLang(code)}
          className={`${base} ${lang === code ? on : off}`}>
          {code.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
