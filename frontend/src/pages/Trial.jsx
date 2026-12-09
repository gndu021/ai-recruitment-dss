import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getTrialSessions } from "../api.js";
import { PageHeader } from "../components/Layout.jsx";
import { useI18n } from "../i18n.jsx";

const TONE = {
  not_started: "bg-line-faint text-ink-700",
  in_progress: "bg-brand-50 text-brand-dark",
  submitted: "bg-info-bg text-info",
};

/** Participant's study plan: candidates in the planned order, each with its condition. */
export default function Trial() {
  const { t } = useI18n();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => { getTrialSessions().then(setRows).catch((e) => setError(e.message)); }, []);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!rows) return <p className="text-ink-600">{t("common.loading")}</p>;
  const next = rows.find((r) => r.status !== "submitted");

  return (
    <>
      <PageHeader title={t("trial.title")} subtitle={t("trial.subtitle")} />
      <section className="card flex flex-col">
        {rows.length === 0 ? (
          <p className="px-6 py-8 text-sm text-ink-600">{t("trial.empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                  <th scope="col" className="px-6 py-3 font-semibold">{t("trial.col.order")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("trial.col.candidate")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("trial.col.mode")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("trial.col.status")}</th>
                  <th scope="col" className="px-6 py-3"><span className="sr-only-label">{t("trial.open")}</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-line-soft">
                    <td className="px-6 py-4 font-semibold tabular-nums">{r.position}</td>
                    <td className="px-3 py-4 font-display font-semibold">{r.anonymized_code}</td>
                    <td className="px-3 py-4">{t(`trial.mode.${r.condition}`)}</td>
                    <td className="px-3 py-4"><span className={`pill ${TONE[r.status]}`}>{t(`trial.status.${r.status}`)}</span></td>
                    <td className="px-6 py-4 text-right">
                      {r.status === "submitted" ? <span className="text-[13px] text-ink-600">{t("trial.done")}</span> : (
                        <Link to={`/trial/${r.id}`}
                          className={`inline-flex h-9 items-center rounded-lg px-3.5 text-[13px] font-semibold no-underline ${
                            r.id === next?.id ? "bg-brand text-white hover:bg-brand-dark" : "border border-line-strong text-ink hover:bg-line-faint"}`}>
                          {t("trial.open")}
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <p className="text-xs text-ink-600">{t("trial.note")}</p>
    </>
  );
}
