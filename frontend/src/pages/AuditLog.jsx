import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getActiveRubric, getAuditActors, getAuditLogs } from "../api.js";
import { PageHeader } from "../components/Layout.jsx";
import { ACTION_TONE, AUDIT_ACTIONS, auditDetail } from "../components/detail/labels.js";
import { formatDateTime } from "../format.js";
import { useI18n } from "../i18n.jsx";

const EMPTY = { actor: "all", action: "all", date_from: "", date_to: "" };

export default function AuditLog() {
  const { t, lang, locale } = useI18n();
  const [filters, setFilters] = useState(EMPTY);
  const [rows, setRows] = useState(null);
  const [actors, setActors] = useState([]);
  const [rubric, setRubric] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    Promise.all([getAuditActors(), getActiveRubric()]).then(([a, r]) => { setActors(a); setRubric(r); })
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    setRows(null);
    getAuditLogs({ ...filters, limit: 500 }).then(setRows).catch((e) => setError(e.message));
  }, [filters]);

  const set = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));
  const record = (r) => {
    if (r.candidate_code) return <span className="font-display font-semibold">{r.candidate_code}</span>;
    if (r.entity_type === "rubric") return t("audit.model", { version: r.after?.version ?? "" });
    return "—";
  };

  return (
    <>
      <PageHeader title={t("nav.audit")} subtitle={t("audit.subtitle")} />
      <section aria-labelledby="records" className="card flex flex-col">
        <div className="flex flex-wrap items-end gap-4 border-b border-line px-6 py-5">
          <h2 id="records" className="mb-2.5 mr-auto font-display text-xl font-semibold">
            {t("audit.records")} {rows && <span className="font-sans text-sm font-medium text-ink-600">· {t("audit.count", { n: rows.length })}</span>}
          </h2>
          <label className="flex flex-col gap-1.5 text-[13px] font-semibold text-ink-700">{t("audit.user")}
            <select value={filters.actor} onChange={set("actor")} className="field min-w-[200px]">
              <option value="all">{t("audit.allUsers")}</option>
              {actors.map((a) => (
                <option key={a.actor} value={a.actor}>{a.actor}{a.actor_role ? ` · ${t(`role.${a.actor_role}`)}` : ""}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-[13px] font-semibold text-ink-700">{t("audit.action")}
            <select value={filters.action} onChange={set("action")} className="field min-w-[200px]">
              <option value="all">{t("audit.allActions")}</option>
              {AUDIT_ACTIONS.map((a) => <option key={a} value={a}>{t(`action.${a}`)}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-[13px] font-semibold text-ink-700">{t("audit.from")}
            <input type="date" value={filters.date_from} onChange={set("date_from")} className="field" />
          </label>
          <label className="flex flex-col gap-1.5 text-[13px] font-semibold text-ink-700">{t("audit.to")}
            <input type="date" value={filters.date_to} onChange={set("date_to")} className="field" />
          </label>
          <button type="button" onClick={() => setFilters(EMPTY)} className="h-11 px-3.5 text-sm font-semibold text-brand hover:text-brand-dark">
            {t("audit.clear")}
          </button>
        </div>
        {error && <p className="px-6 py-4 text-warn">{t("common.error", { msg: error })}</p>}
        {!rows && !error && <p className="px-6 py-4 text-ink-600">{t("common.loading")}</p>}
        {rows && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1040px] border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                  <th scope="col" className="px-6 py-3 font-semibold">{t("audit.time")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("audit.user")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("audit.action")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("audit.record")}</th>
                  <th scope="col" className="p-3 font-semibold">{t("hist.detail")}</th>
                  <th scope="col" className="px-6 py-3 font-semibold">{t("hist.reason")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-line-soft align-top">
                    <td className="whitespace-nowrap px-6 py-3.5 tabular-nums text-ink-700">{formatDateTime(r.created_at, locale)}</td>
                    <td className="px-3 py-3.5">
                      <span className="block font-semibold">{r.actor === "system" ? t("audit.system") : r.actor}</span>
                      <span className="text-xs text-ink-600">{r.actor_role ? t(`role.${r.actor_role}`) : r.actor === "cli" ? t("audit.cli") : t("audit.automatic")}</span>
                    </td>
                    <td className="px-3 py-3.5"><span className={`pill ${ACTION_TONE[r.action] || "bg-line-faint text-ink-700"}`}>{t(`action.${r.action}`)}</span></td>
                    <td className="whitespace-nowrap px-3 py-3.5">{record(r)}</td>
                    <td className="max-w-[420px] px-3 py-3.5 leading-normal text-ink-800">{auditDetail(r, { t, lang, locale, rubric })}</td>
                    <td className="max-w-[300px] px-6 py-3.5 leading-normal text-ink-700">{r.reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {rows.length === 0 && <p className="px-6 py-8 text-center text-sm text-ink-600">{t("audit.empty")}</p>}
          </div>
        )}
      </section>
      <p className="text-xs text-ink-600">{t("audit.note")} <Link to="/" className="font-semibold">{t("common.back")}</Link></p>
    </>
  );
}
