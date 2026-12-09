import { criterionName } from "../../criteria.js";
import { formatScore, formatWeight } from "../../format.js";

/** Display name of the CV extractor stored on a profile ("rule_based_v2", "llm_v1:<model>"). */
export const readerName = (extractor, t) =>
  !extractor ? "—" : extractor.startsWith("llm") ? t("new.reader.llm") : t("new.reader.rule_based");

export const AUDIT_ACTIONS = [
  "login", "login_failed", "candidate_created", "cv_parsed", "interview_analyzed", "score_computed",
  "score_overridden", "absence_confirmed", "candidate_erased", "rubric_weights_updated", "rubric_activated_from_file", "trial_planned", "trial_started", "trial_submitted",
  "trial_reset", "user_created",
  "password_changed", "user_deactivated",
];

export const ACTION_TONE = {
  score_overridden: "bg-brand-50 text-brand-dark",
  absence_confirmed: "bg-brand-50 text-brand-dark",
  candidate_erased: "bg-warn-bg text-warn",
  score_computed: "bg-info-bg text-info",
  cv_parsed: "bg-teal-bg text-teal",
  interview_analyzed: "bg-teal-bg text-teal",
  rubric_weights_updated: "bg-warn-bg text-warn",
  login_failed: "bg-warn-bg text-warn",
};

const critLabel = (rubric, path, lang) => {
  const [cid, crit] = (path || "").split(".");
  const c = rubric?.components.find((x) => x.id === cid)?.criteria.find((x) => x.id === crit);
  return c ? criterionName(c, lang) : path;
};

function weightChanges(before, after, rubric, t, lang, locale) {
  const changes = [];
  const w = (v) => formatWeight(v, locale);
  Object.entries(after?.component_weights || {}).forEach(([cid, v]) => {
    const old = before?.component_weights?.[cid];
    if (old !== v) changes.push(`${t(`comp.${cid}`)} ${w(old)} → ${w(v)}`);
  });
  Object.entries(after?.weights || {}).forEach(([cid, crits]) => Object.entries(crits).forEach(([crit, v]) => {
    const old = before?.weights?.[cid]?.[crit];
    if (old !== v) changes.push(`${critLabel(rubric, `${cid}.${crit}`, lang)} ${w(old)} → ${w(v)}`);
  }));
  return changes.join(" · ");
}

/** Human-readable details of an audit row (shared by the candidate history and the audit log). */
export function auditDetail(r, { t, lang, locale, rubric }) {
  const a = r.after || {};
  const score = (v) => (v == null ? t("status.not_verified")
    : v === "confirmed_absent" ? t("absence.label") : formatScore(v, locale));
  switch (r.action) {
    case "score_overridden":
      return `${critLabel(rubric, a.criterion, lang)}: ${score(r.before?.score)} → ${score(a.score)}`;
    case "absence_confirmed":
      return `${critLabel(rubric, a.criterion, lang)}: ${t("absence.audit", { score: formatScore(a.score, locale) })}`
        + (a.rule_status === "pending_ie_approval" ? ` · ${t("absence.pending")}` : "");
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
    case "candidate_erased": {
      const rm = a.removed || {};
      return t("hist.erased", { files: rm.files ?? 0, evaluations: rm.evaluations ?? 0 });
    }
    case "rubric_weights_updated":
      return `${t("audit.newVersion", { version: a.version })}: ${weightChanges(r.before, a, rubric, t, lang, locale)}`;
    case "rubric_activated_from_file":
      return t("audit.fromFile", { version: a.version });
    case "login":
      return t("audit.loginOk");
    case "login_failed":
      return t("audit.loginFailed", { user: r.entity_id });
    case "user_created":
      return `${a.username} · ${t(`role.${a.role}`)}`;
    default:
      return "";
  }
}
