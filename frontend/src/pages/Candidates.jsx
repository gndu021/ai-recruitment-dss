import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getActiveRubric, getCandidates } from "../api.js";
import { useAuth } from "../auth.jsx";
import { PageHeader } from "../components/Layout.jsx";
import { formatDateTime, formatScore, formatWeight } from "../format.js";
import { useI18n } from "../i18n.jsx";

const STATUSES = ["uploaded", "parsed", "scored", "reviewed"];
const STATUS_TONE = {
  uploaded: "bg-line-faint text-ink-700",
  parsed: "bg-teal-bg text-teal",
  scored: "bg-brand-50 text-brand-dark",
  reviewed: "bg-info-bg text-info",
  erased: "bg-line-faint text-ink-600",
};
const FILTERS = [...STATUSES, "erased"];

export function StatusPill({ status }) {
  const { t } = useI18n();
  return <span className={`pill ${STATUS_TONE[status]}`}>{t(`status.${status}`)}</span>;
}

function StatusSteps({ status }) {
  if (status === "erased") return null;
  const idx = STATUSES.indexOf(status);
  return (
    <div aria-hidden="true" className="flex gap-[3px]">
      {STATUSES.map((s, i) => <span key={s} className={`h-1 w-[18px] rounded-sm ${i <= idx ? "bg-brand" : "bg-line-soft"}`} />)}
    </div>
  );
}

export function WarningBadge({ children }) {
  return (
    <span className="pill bg-warn-bg font-bold text-warn">
      <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6"
        strokeLinecap="round" strokeLinejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
        <line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></svg>
      {children}
    </span>
  );
}

function FinalCell({ c }) {
  const { t, locale } = useI18n();
  if (!c.final_status) return <span className="text-[13px] text-ink-600">{t("list.notScored")}</span>;
  if (c.final_status === "complete") {
    return <span className="inline-block min-w-[52px] rounded-lg bg-ink px-2 py-1 text-center text-[15px] font-bold tabular-nums text-white">
      {formatScore(c.total_indicative_score, locale)}</span>;
  }
  // Final score is never computed without every required component (no interview, unverified criteria).
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-[13px] text-ink-600">{t("list.notComputed")}</span>
      <span className="rounded-md border border-dashed border-ink-400 px-2 py-[3px] text-xs font-medium text-ink-700">
        {c.final_status === "missing_component" ? t("list.cvOnly") : t("list.incomplete")}
      </span>
    </div>
  );
}

export default function Candidates() {
  const { user } = useAuth();
  const { t, locale } = useI18n();
  const [rows, setRows] = useState(null);
  const [rubric, setRubric] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("updated");
  const [status, setStatus] = useState("all");

  useEffect(() => {
    Promise.all([getCandidates(), getActiveRubric()])
      .then(([list, r]) => { setRows(list); setRubric(r); })
      .catch((e) => setError(e.message));
  }, []);

  const shown = useMemo(() => {
    if (!rows) return [];
    const q = query.trim().toLowerCase();
    const list = rows.filter((c) => (status === "all" || c.status === status) && c.anonymized_code.toLowerCase().includes(q));
    const by = {
      updated: (a, b) => b.updated_at.localeCompare(a.updated_at),
      code: (a, b) => a.anonymized_code.localeCompare(b.anonymized_code),
      final: (a, b) => (b.total_indicative_score ?? -1) - (a.total_indicative_score ?? -1),
    }[sort];
    return [...list].sort(by);
  }, [rows, query, sort, status]);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!rows || !rubric) return <p className="text-ink-600">{t("common.loading")}</p>;

  const weight = (id) => rubric.components.find((c) => c.id === id)?.weight ?? 0;
  const counts = Object.fromEntries(FILTERS.map((s) => [s, rows.filter((c) => c.status === s).length]));

  return (
    <>
      <PageHeader title={t("list.title")} subtitle={t("list.subtitle")}
        action={user.role === "hr_reviewer" && (
          <Link to="/new" className="btn-primary">
            <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4"
              strokeLinecap="round"><line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" /></svg>
            {t("nav.new")}
          </Link>
        )} />

      <section aria-labelledby="list-heading" className="card flex flex-col">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line px-6 py-5">
          <h2 id="list-heading" className="font-display text-xl font-semibold">
            {t("list.heading")} <span className="font-sans text-sm font-medium text-ink-600">· {t("list.count", { n: shown.length })}</span>
          </h2>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-[13px] text-ink-600">{t("list.search")}
              <input type="search" placeholder="CAND-…" value={query} onChange={(e) => setQuery(e.target.value)} className="field w-[180px]" />
            </label>
            <label className="flex items-center gap-2 text-[13px] text-ink-600">{t("list.sort")}
              <select value={sort} onChange={(e) => setSort(e.target.value)} className="field">
                {["updated", "final", "code"].map((k) => <option key={k} value={k}>{t(`list.sort.${k}`)}</option>)}
              </select>
            </label>
          </div>
        </div>

        <div role="group" aria-label={t("list.filter")} className="flex flex-wrap gap-2 px-6 pb-1 pt-4">
          {[["all", t("list.all"), rows.length], ...FILTERS.filter((s) => s !== "erased" || counts.erased > 0).map((s) => [s, t(`status.${s}`), counts[s]])].map(([id, label, n]) => {
            const on = status === id;
            return (
              <button key={id} type="button" aria-pressed={on} onClick={() => setStatus(id)}
                className={`inline-flex h-[38px] items-center gap-2 rounded-full border px-3.5 text-[13px] font-semibold ${
                  on ? "border-ink bg-ink text-white" : "border-line-strong bg-white text-ink-700"}`}>
                {label}
                <span className={`rounded-full px-[7px] py-px text-xs font-semibold ${on ? "bg-ink-700 text-white" : "bg-line-faint text-ink-700"}`}>{n}</span>
              </button>
            );
          })}
        </div>

        <div className="overflow-x-auto py-2">
          <table className="w-full min-w-[1040px] border-collapse text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                <th scope="col" className="px-6 py-3 font-semibold">{t("list.col.code")}</th>
                <th scope="col" className="p-3 font-semibold">{t("list.col.status")}</th>
                <th scope="col" className="p-3 text-right font-semibold">{t("list.col.cv")}</th>
                <th scope="col" className="p-3 text-right font-semibold">{t("list.col.interview")}</th>
                <th scope="col" className="p-3 font-semibold">{t("list.col.final")}</th>
                <th scope="col" className="p-3 font-semibold">{t("list.col.warnings")}</th>
                <th scope="col" className="p-3 font-semibold">{t("list.col.updated")}</th>
                <th scope="col" className="px-6 py-3"><span className="sr-only-label">{t("list.open")}</span></th>
              </tr>
            </thead>
            <tbody>
              {shown.map((c) => (
                <tr key={c.id} className="border-t border-line-soft">
                  <td className="px-6 py-4">
                    <Link to={`/candidates/${c.id}`} className="font-display text-[15px] font-semibold text-ink no-underline">{c.anonymized_code}</Link>
                  </td>
                  <td className="px-3 py-4">
                    <div className="flex flex-col gap-1.5"><span className="self-start"><StatusPill status={c.status} /></span><StatusSteps status={c.status} /></div>
                  </td>
                  <td className="px-3 py-4 text-right font-semibold tabular-nums">{formatScore(c.cv_score, locale)}</td>
                  <td className="px-3 py-4 text-right font-semibold tabular-nums">
                    {c.final_status === "missing_component" && c.interview_score == null
                      ? <span className="text-[13px] font-normal text-ink-600">{t("list.noInterview")}</span>
                      : formatScore(c.interview_score, locale)}
                  </td>
                  <td className="px-3 py-4"><FinalCell c={c} /></td>
                  <td className="px-3 py-4">
                    <div className="flex flex-wrap gap-1.5">
                      {c.warning_count > 0 && <WarningBadge>{t("list.warnings", { n: c.warning_count })}</WarningBadge>}
                      {c.interview_checks > 0 && <span className="pill bg-line-faint text-ink-700">{t("list.checks", { n: c.interview_checks })}</span>}
                      {c.warning_count === 0 && c.interview_checks === 0 && <span className="text-[13px] text-ink-600">{t("common.none")}</span>}
                    </div>
                  </td>
                  <td className="px-3 py-4 text-[13px] text-ink-600">{formatDateTime(c.updated_at, locale)}</td>
                  <td className="px-6 py-4 text-right">
                    <Link to={`/candidates/${c.id}`}
                      className="inline-flex h-9 items-center rounded-lg border border-line-strong px-3.5 text-[13px] font-semibold text-ink no-underline hover:bg-line-faint">
                      {t("list.open")}
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="px-6 py-8 text-center text-sm text-ink-600">{t("list.empty")}</p>}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-6 py-4 text-[13px] text-ink-600">
          <span>{t("list.formula", { cv: formatWeight(weight("cv"), locale), iv: formatWeight(weight("interview"), locale), version: rubric.version })}</span>
          <span>{t("app.advisory")}</span>
        </div>
      </section>
    </>
  );
}
