import { useEffect, useState } from "react";
import { getHistory } from "../../api.js";
import { criterionName } from "../../criteria.js";
import { formatDateTime, formatScore } from "../../format.js";
import { useI18n } from "../../i18n.jsx";
import { readerName } from "./labels.js";

const TONE = {
  score_overridden: "bg-brand-50 text-brand-dark",
  score_computed: "bg-info-bg text-info",
  cv_parsed: "bg-teal-bg text-teal",
  interview_analyzed: "bg-teal-bg text-teal",
};

export default function HistoryTab({ candidateId, rubric, refreshKey }) {
  const { t, lang, locale } = useI18n();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => { getHistory(candidateId).then(setRows).catch((e) => setError(e.message)); }, [candidateId, refreshKey]);

  const critLabel = (path) => {
    const [cid, crit] = (path || "").split(".");
    const c = rubric.components.find((x) => x.id === cid)?.criteria.find((x) => x.id === crit);
    return c ? criterionName(c, lang) : path;
  };
  const scoreText = (v) => (v == null ? t("status.not_verified") : formatScore(v, locale));

  const detail = (r) => {
    const a = r.after || {};
    switch (r.action) {
      case "score_overridden":
        return <><strong>{critLabel(a.criterion)}</strong>: {scoreText(r.before?.score)} → {scoreText(a.score)}</>;
      case "score_computed": {
        const cs = a.component_scores || {};
        return t("hist.scored", { cv: formatScore(cs.cv, locale), iv: formatScore(cs.interview, locale),
          final: a.total_indicative_score == null ? t("list.notComputed") : formatScore(a.total_indicative_score, locale),
          version: a.model_version });
      }
      case "cv_parsed":
        return t("hist.cv", { reader: readerName(a.extractor, t), n: (a.warnings || []).length })
          + (a.fallback_from ? ` · ${t("hist.fallback")}` : "");
      case "interview_analyzed":
        return t(a.source === "recording" ? "hist.ivRecording" : "hist.ivText", { n: a.segments, flagged: a.segments_flagged });
      case "candidate_created":
        return t("hist.created");
      default:
        return "";
    }
  };

  return (
    <section aria-labelledby="history" className="card flex flex-col">
      <div className="flex flex-col gap-1 border-b border-line px-6 py-[18px]">
        <h2 id="history" className="font-display text-lg font-semibold">{t("detail.tab.history")}</h2>
        <span className="text-[13px] text-ink-600">{t("hist.note")}</span>
      </div>
      {error && <p className="px-6 py-4 text-warn">{t("common.error", { msg: error })}</p>}
      {!rows && !error && <p className="px-6 py-4 text-ink-600">{t("common.loading")}</p>}
      {rows && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                <th scope="col" className="px-6 py-3 font-semibold">{t("hist.when")}</th>
                <th scope="col" className="p-3 font-semibold">{t("hist.who")}</th>
                <th scope="col" className="p-3 font-semibold">{t("hist.action")}</th>
                <th scope="col" className="p-3 font-semibold">{t("hist.detail")}</th>
                <th scope="col" className="px-6 py-3 font-semibold">{t("hist.reason")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-line-soft align-top">
                  <td className="whitespace-nowrap px-6 py-3.5 tabular-nums text-ink-700">{formatDateTime(r.created_at, locale)}</td>
                  <td className="px-3 py-3.5">
                    <span className="block font-semibold">{r.actor}</span>
                    {r.actor_role && <span className="text-xs text-ink-600">{t(`role.${r.actor_role}`)}</span>}
                  </td>
                  <td className="px-3 py-3.5"><span className={`pill ${TONE[r.action] || "bg-line-faint text-ink-700"}`}>{t(`action.${r.action}`)}</span></td>
                  <td className="px-3 py-3.5 leading-normal text-ink-800">{detail(r)}</td>
                  <td className="px-6 py-3.5 leading-normal text-ink-700">{r.reason || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
