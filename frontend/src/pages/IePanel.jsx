import { useCallback, useEffect, useMemo, useState } from "react";
import { getActiveRubric, getRubricHistory, sensitivity, updateWeights } from "../api.js";
import { PageHeader } from "../components/Layout.jsx";
import { MIN_REASON } from "../components/detail/OverrideModal.jsx";
import { componentName, criterionName } from "../criteria.js";
import { formatDateTime, formatScore, formatWeight } from "../format.js";
import { useI18n } from "../i18n.jsx";

// Weights are edited as whole percentages (slider step 5 = 0.05) so group sums are exact.
const pct = (w) => Math.round(w * 100);
const fromRubric = (rubric) => ({
  component: Object.fromEntries(rubric.components.map((c) => [c.id, pct(c.weight)])),
  criteria: Object.fromEntries(rubric.components.map((c) => [c.id, Object.fromEntries(c.criteria.map((k) => [k.id, pct(k.weight)]))])),
});
const sum = (o) => Object.values(o).reduce((a, b) => a + b, 0);
const toWeights = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v / 100]));

function Slider({ id, label, value, active, onChange }) {
  const { t, locale } = useI18n();
  return (
    <div className="flex flex-col gap-1">
      <div className="flex justify-between gap-3 text-[13px]">
        <label htmlFor={id} className="font-medium text-ink-700">{label}</label>
        <span className="font-bold tabular-nums">
          {formatWeight(value / 100, locale)}
          {value !== active && <span className="font-medium text-ink-600"> · {t("ie.active")}: {formatWeight(active / 100, locale)}</span>}
        </span>
      </div>
      <input id={id} type="range" min={0} max={100} step={5} value={value} onChange={(e) => onChange(Number(e.target.value))}
        className="h-6 w-full accent-brand" />
    </div>
  );
}

function Group({ title, values, active, labels, onChange, minPositive }) {
  const { t, locale } = useI18n();
  const total = sum(values);
  const ok = total === 100;
  const zero = minPositive && Object.values(values).some((v) => v === 0);
  return (
    <section className="card flex flex-col gap-3.5 px-6 py-[22px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-lg font-semibold">{title}</h2>
        <span className={`pill font-bold tabular-nums ${ok ? "bg-info-bg text-info" : "bg-warn-bg text-warn"}`}>
          {ok ? t("ie.sumOk") : t("ie.sumBad", { sum: formatWeight(total / 100, locale) })}
        </span>
      </div>
      {Object.keys(values).map((id) => (
        <Slider key={id} id={`w-${id}`} label={labels[id]} value={values[id]} active={active[id]} onChange={(v) => onChange(id, v)} />
      ))}
      {zero && <p className="text-[13px] font-semibold text-warn">{t("ie.requiredZero")}</p>}
    </section>
  );
}

export default function IePanel() {
  const { t, lang, locale } = useI18n();
  const [rubric, setRubric] = useState(null);
  const [history, setHistory] = useState([]);
  const [w, setW] = useState(null);
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => Promise.all([getActiveRubric(), getRubricHistory()]).then(([r, h]) => {
    setRubric(r); setHistory(h); setW(fromRubric(r));
  }).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const active = useMemo(() => (rubric ? fromRubric(rubric) : null), [rubric]);
  const valid = w && sum(w.component) === 100 && Object.values(w.criteria).every((g) => sum(g) === 100)
    && Object.values(w.component).every((v) => v > 0);
  const changed = w && active && JSON.stringify(w) !== JSON.stringify(active);
  const reasonOk = reason.trim().length >= MIN_REASON;

  const body = useMemo(() => w && ({
    component_weights: toWeights(w.component),
    weights: Object.fromEntries(Object.entries(w.criteria).map(([cid, g]) => [cid, toWeights(g)])),
  }), [w]);

  // What-if from the engine on stored evaluations; nothing is saved.
  useEffect(() => {
    if (!valid || !body) return undefined;
    const timer = setTimeout(() => sensitivity(body).then(setPreview).catch(() => setPreview(null)), 350);
    return () => clearTimeout(timer);
  }, [body, valid]);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!rubric || !w) return <p className="text-ink-600">{t("common.loading")}</p>;

  const save = async () => {
    setBusy(true); setMessage(null); setError(null);
    try {
      const r = await updateWeights({ ...body, reason: reason.trim() });
      setReason("");
      await load();
      setMessage(t("ie.saved", { version: r.version }));
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  const hint = !changed ? t("ie.noChange") : !valid ? t("ie.invalid") : !reasonOk
    ? t("ov.reasonShort", { n: reason.trim().length, min: MIN_REASON }) : t("ie.readyToSave");
  const compLabels = Object.fromEntries(rubric.components.map((c) => [c.id, componentName(c, lang)]));
  const delta = (r) => (r.current_score == null || r.new_score == null ? null : r.new_score - r.current_score);

  return (
    <>
      <PageHeader title={t("ie.title")}
        subtitle={t("ie.subtitle", { version: rubric.version })}
        action={<button type="button" onClick={() => setW(fromRubric(rubric))} className="btn-secondary">{t("ie.reset")}</button>} />
      <p className="-mt-2 flex items-center gap-2 text-[13px] text-ink-600">
        <span className="pill bg-brand-50 font-bold text-brand-dark">{t("ie.onlyIe")}</span>{t("ie.scope")}
      </p>
      {message && <p role="status" className="rounded-[10px] border border-info-bg bg-info-bg px-4 py-3 text-sm font-semibold text-info">{message}</p>}

      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[1_1_440px] flex-col gap-5">
          <Group title={t("ie.components")} values={w.component} active={active.component} labels={compLabels} minPositive
            onChange={(id, v) => setW({ ...w, component: { ...w.component, [id]: v } })} />
          {rubric.components.map((comp) => (
            <Group key={comp.id} title={t("ie.criteriaOf", { name: componentName(comp, lang) })} values={w.criteria[comp.id]}
              active={active.criteria[comp.id]} labels={Object.fromEntries(comp.criteria.map((c) => [c.id, criterionName(c, lang)]))}
              onChange={(id, v) => setW({ ...w, criteria: { ...w.criteria, [comp.id]: { ...w.criteria[comp.id], [id]: v } } })} />
          ))}
          <section className="card flex flex-col gap-3 px-6 py-[22px]">
            <label htmlFor="ie-reason" className="font-display text-lg font-semibold">
              {t("ie.reason")} <span className="font-sans text-xs text-warn">{t("new.required")}</span></label>
            <textarea id="ie-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("ie.reasonPlaceholder")}
              className="resize-y rounded-[10px] border border-line-strong p-3 text-sm leading-normal" />
            {error && <p role="alert" className="text-sm font-semibold text-warn">{error}</p>}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-[13px] text-ink-600">{hint}</span>
              <button type="button" onClick={save} disabled={!changed || !valid || !reasonOk || busy} className="btn-primary">{t("ie.save")}</button>
            </div>
          </section>
        </div>

        <div className="flex min-w-0 flex-[1.2_1_520px] flex-col gap-5">
          <section aria-labelledby="preview" className="card flex flex-col">
            <div className="flex flex-col gap-1 border-b border-line px-6 py-5">
              <h2 id="preview" className="font-display text-lg font-semibold">{t("ie.previewTitle")}</h2>
              <span className="text-[13px] text-ink-600">{t("ie.previewText")}</span>
            </div>
            {!valid && <p className="px-6 py-4 text-sm text-warn">{t("ie.invalid")}</p>}
            {valid && preview && (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] border-collapse text-sm">
                  <thead>
                    <tr className="text-left text-xs uppercase tracking-[0.04em] text-ink-600">
                      <th scope="col" className="px-6 py-3 font-semibold">{t("ie.col.candidate")}</th>
                      <th scope="col" className="p-3 text-right font-semibold">{t("ie.col.current")}</th>
                      <th scope="col" className="p-3 text-right font-semibold">{t("ie.col.new")}</th>
                      <th scope="col" className="p-3 text-right font-semibold">{t("ie.col.delta")}</th>
                      <th scope="col" className="px-6 py-3 font-semibold">{t("ie.col.rank")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r) => {
                      const d = delta(r);
                      return (
                        <tr key={r.candidate_id} className="border-t border-line-soft">
                          <td className="px-6 py-3.5">
                            <span className="block font-display font-semibold">{r.anonymized_code}</span>
                            {r.final_status !== "complete" && (
                              <span className="text-xs text-ink-600">{r.final_status === "missing_component" ? t("list.cvOnly") : t("list.incomplete")}</span>
                            )}
                          </td>
                          <td className="px-3 py-3.5 text-right tabular-nums">{r.current_score == null ? t("list.notComputed") : formatScore(r.current_score, locale)}</td>
                          <td className="px-3 py-3.5 text-right font-bold tabular-nums">{r.new_score == null ? t("list.notComputed") : formatScore(r.new_score, locale)}</td>
                          <td className={`px-3 py-3.5 text-right font-bold tabular-nums ${d == null || Math.abs(d) < 0.05 ? "text-ink-600" : d > 0 ? "text-info" : "text-warn"}`}>
                            {d == null ? "—" : Math.abs(d) < 0.05 ? formatScore(0, locale) : `${d > 0 ? "+" : "−"}${formatScore(Math.abs(d), locale)}`}
                          </td>
                          <td className="whitespace-nowrap px-6 py-3.5 tabular-nums">
                            {r.new_rank == null ? "—" : r.current_rank === r.new_rank ? t("ie.rankSame", { r: r.new_rank })
                              : `${r.current_rank ?? "—"}. → ${r.new_rank}.`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {preview.rows.length === 0 && <p className="px-6 py-4 text-sm text-ink-600">{t("ie.noScored")}</p>}
                {preview.other_versions_exist && <p className="px-6 pb-4 text-xs text-ink-600">{t("ie.otherVersions")}</p>}
              </div>
            )}
          </section>

          <section aria-labelledby="versions" className="card flex flex-col">
            <div className="border-b border-line px-6 py-5"><h2 id="versions" className="font-display text-lg font-semibold">{t("ie.versions")}</h2></div>
            {history.map((v) => (
              <div key={v.id} className="flex items-start gap-3.5 border-b border-line-faint px-6 py-4">
                <span className={`flex h-8 min-w-[64px] flex-none items-center justify-center rounded-lg px-2 text-[13px] font-bold ${
                  v.is_active ? "bg-ink text-white" : "bg-line-faint text-ink-700"}`}>{v.version}</span>
                <div className="flex flex-1 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold">{v.approved_by}</span>
                    <span className="text-[13px] text-ink-600">{formatDateTime(v.created_at, locale)}</span>
                    {v.is_active && <span className="pill bg-info-bg font-bold text-info">{t("ie.activeBadge")}</span>}
                  </div>
                  <span className="text-[13px] tabular-nums text-ink-700">
                    {v.components.map((c) => `${componentName(c, lang)} ${formatWeight(c.weight, locale)}`).join(" · ")}
                  </span>
                  <span className="text-[13px] leading-normal text-ink-600">
                    {t("ie.reasonLabel")}: {v.change_reason || (v.version.includes("+w") ? "—" : t("ie.fromFiles"))}
                  </span>
                </div>
              </div>
            ))}
          </section>
        </div>
      </div>
    </>
  );
}
