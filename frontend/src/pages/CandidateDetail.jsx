import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getCandidate } from "../api.js";
import CvEvidenceViewer from "../components/CvEvidenceViewer.jsx";
import InterviewPlayer from "../components/InterviewPlayer.jsx";
import { useI18n } from "../i18n.jsx";
import { StatusPill } from "./Candidates.jsx";

// Interim detail view: the tabbed design (CV evidence, interview, scoring, history) replaces it in step 3.
export default function CandidateDetail() {
  const { id } = useParams();
  const { t } = useI18n();
  const [candidate, setCandidate] = useState(null);
  const [highlight, setHighlight] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => { getCandidate(id).then(setCandidate).catch((e) => setError(e.message)); }, [id]);

  if (error) return <p className="text-warn">{t("common.error", { msg: error })}</p>;
  if (!candidate) return <p className="text-ink-600">{t("detail.loading")}</p>;

  return (
    <>
      <Link to="/" className="self-start text-sm font-semibold text-ink-600 no-underline">{t("common.back")}</Link>
      <section className="card flex flex-wrap items-center gap-3 p-6">
        <h1 className="font-display text-[30px] font-semibold">{candidate.anonymized_code}</h1>
        <StatusPill status={candidate.status} />
      </section>
      <CvEvidenceViewer candidate={candidate} highlight={highlight} onHighlight={setHighlight} />
      <InterviewPlayer analysis={candidate.interview_analysis} />
      <p className="text-xs text-ink-600">{t("app.advisory")}</p>
    </>
  );
}
