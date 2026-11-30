import { useEffect, useMemo, useRef, useState } from "react";
import { analyzeInterview, getInterviewMediaUrl } from "../../api.js";
import { criterionName } from "../../criteria.js";
import { formatSeconds } from "../../format.js";
import { useI18n } from "../../i18n.jsx";
import Dropzone from "../Dropzone.jsx";

const REC_ACCEPT = "audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.oga,.flac,.webm,.mp4,.mov,.mkv";

function CheckBadge({ reasons }) {
  const { t } = useI18n();
  return (
    <span className="self-start rounded-md bg-warn-bg px-2 py-0.5 text-xs font-bold text-warn">
      {t("iv.check")}: {reasons.map((r) => t(`reason.${r}`)).join(", ")}
    </span>
  );
}

/** Reviewer adds a recording or transcript to a candidate that has no interview yet. */
function AddInterview({ candidateId, onAdded }) {
  const { t } = useI18n();
  const [mode, setMode] = useState("rec");
  const [file, setFile] = useState(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState(null);

  const ready = mode === "rec" ? !!file : !!text.trim();
  const submit = async () => {
    setBusy(true); setError(null); setProgress(0);
    try {
      await analyzeInterview(candidateId, mode === "rec" ? { file } : { text }, setProgress);
      onAdded();
    } catch (err) {
      setError(err.status === 503 ? t("new.err.stt") : err.message);
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div role="group" aria-label={t("new.iv.mode")} className="flex flex-wrap gap-2">
        {["rec", "text"].map((id) => (
          <button key={id} type="button" aria-pressed={mode === id} disabled={busy} onClick={() => setMode(id)}
            className={`h-10 rounded-full border px-3.5 text-[13px] font-semibold ${
              mode === id ? "border-ink bg-ink text-white" : "border-line-strong bg-white text-ink-700"}`}>{t(`new.iv.${id}`)}</button>
        ))}
      </div>
      {mode === "rec" ? (
        <Dropzone file={file} onFile={setFile} accept={REC_ACCEPT} disabled={busy} tone="neutral"
          title={t("new.iv.drop")} hint={t("new.iv.hint")} buttonLabel={t("new.iv.choose")}
          icon={<svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
            strokeLinecap="round" strokeLinejoin="round"><polygon points="23 7 16 12 23 17 23 7" /><rect x="1" y="5" width="15" height="14" rx="2" /></svg>} />
      ) : (
        <div className="flex flex-col gap-1.5">
          <label htmlFor="add-transcript" className="text-sm font-semibold">{t("new.iv.textLabel")}</label>
          <textarea id="add-transcript" rows={6} value={text} disabled={busy} onChange={(e) => setText(e.target.value)}
            placeholder={"[00:12] Görüşmeci: …\n[00:25] Aday: …"}
            className="resize-y rounded-[10px] border border-line-strong p-3 font-mono text-sm leading-relaxed" />
          <span className="text-xs text-ink-600">{t("new.iv.textHint")}</span>
        </div>
      )}
      {error && <p role="alert" className="text-sm font-semibold text-warn">{error}</p>}
      <div className="flex items-center justify-end gap-3">
        {busy && <span className="text-[13px] text-ink-600">
          {progress < 1 && mode === "rec" ? t("new.state.uploading", { p: Math.round(progress * 100) }) : t("iv.processing")}</span>}
        <button type="button" onClick={submit} disabled={!ready || busy} className="btn-primary">{t("iv.add")}</button>
      </div>
    </div>
  );
}

export default function InterviewTab({ candidate, rubric, isReviewer, jump, onChanged }) {
  const { t, lang } = useI18n();
  const analysis = candidate.interview_analysis;
  const [media, setMedia] = useState(null);
  const [mediaError, setMediaError] = useState(false);
  const [time, setTime] = useState(0);
  const mediaRef = useRef(null);
  const lineRefs = useRef([]);

  useEffect(() => {
    if (!candidate.has_interview_media) return undefined;
    let url = null;
    getInterviewMediaUrl(candidate.id).then((m) => { url = m.url; setMedia(m); }).catch(() => setMediaError(true));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [candidate.id, candidate.has_interview_media]);

  const seek = (sec) => {
    setTime(sec);
    const el = mediaRef.current;
    if (el) { el.currentTime = sec; el.play().catch(() => {}); }
  };

  useEffect(() => { if (jump) seek(jump.time); }, [jump]); // eslint-disable-line react-hooks/exhaustive-deps

  const segments = analysis?.transcript_segments ?? [];
  const current = useMemo(() => {
    let idx = -1;
    segments.forEach((s, i) => { if (s.start_sec <= time + 0.01) idx = i; });
    return idx;
  }, [segments, time]);
  useEffect(() => { lineRefs.current[current]?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [current]);

  const interviewCriteria = rubric.components.find((c) => c.id === "interview")?.criteria ?? [];
  const critName = (id) => {
    const c = interviewCriteria.find((x) => x.id === id);
    return c ? criterionName(c, lang) : id;
  };
  const speaker = (s) => (["interviewer", "candidate"].includes(s.toLowerCase()) ? t(`speaker.${s.toLowerCase()}`) : s);

  if (!analysis) {
    return (
      <section className="card flex flex-col gap-4 p-6">
        <div className="flex flex-col gap-1">
          <h2 className="font-display text-lg font-semibold">{t("iv.none")}</h2>
          <p className="text-sm text-ink-600">{t("iv.noneText")}</p>
        </div>
        {isReviewer && <AddInterview candidateId={candidate.id} onAdded={onChanged} />}
      </section>
    );
  }

  const isVideo = media?.type?.startsWith("video");
  return (
    <div className="flex flex-wrap items-start gap-5">
      <div className="flex min-w-0 flex-[1.2_1_520px] flex-col gap-5">
        <section aria-label={t("iv.player")} className="overflow-hidden rounded-[14px] bg-ink text-white">
          {candidate.has_interview_media && media ? (
            isVideo
              ? <video ref={mediaRef} src={media.url} controls onTimeUpdate={(e) => setTime(e.target.currentTime)}
                  className="aspect-video max-h-[360px] w-full bg-ink-800" />
              : <div className="flex flex-col gap-3 p-5">
                  <span className="text-sm font-semibold text-line-strong">{t("iv.recording")}</span>
                  <audio ref={mediaRef} src={media.url} controls onTimeUpdate={(e) => setTime(e.target.currentTime)} className="w-full" />
                </div>
          ) : (
            <p className="p-5 text-sm text-line-strong">
              {candidate.has_interview_media ? (mediaError ? t("iv.mediaError") : t("common.loading")) : t("iv.noMedia")}
            </p>
          )}
        </section>

        <section aria-labelledby="observations" className="card flex flex-col">
          <div className="flex flex-col gap-1 border-b border-line px-5 py-[18px]">
            <h2 id="observations" className="font-display text-lg font-semibold">{t("iv.observations")}</h2>
            <span className="text-[13px] text-ink-600">{t("iv.observationsHint")}</span>
          </div>
          {analysis.rubric_observations.length === 0 && <p className="px-5 py-4 text-sm text-ink-600">{t("iv.noObservations")}</p>}
          {analysis.rubric_observations.map((o, i) => (
            <div key={i} className="flex flex-wrap items-start gap-2.5 border-b border-line-faint px-5 py-3.5">
              <div className="flex min-w-0 flex-[1_1_280px] flex-col gap-1.5">
                <span className="text-sm font-bold">{critName(o.criterion_id)}</span>
                <q className="text-[13px] leading-normal text-ink-700">{o.evidence_quote}</q>
                {o.matched_keywords.length > 0 && (
                  <span className="flex flex-wrap gap-1">
                    {o.matched_keywords.map((k) => <span key={k} className="rounded-md bg-brand-50 px-1.5 py-0.5 text-xs font-semibold text-brand-dark">{k}</span>)}
                  </span>
                )}
                {o.uncertainty_reasons.length > 0 && <CheckBadge reasons={o.uncertainty_reasons} />}
              </div>
              <button type="button" onClick={() => seek(o.timestamp_start)}
                className="h-9 rounded-lg border border-line-strong bg-white px-3 text-[13px] font-semibold tabular-nums hover:bg-line-faint">
                ▶ {formatSeconds(o.timestamp_start)}
              </button>
            </div>
          ))}
        </section>
      </div>

      <section aria-labelledby="transcript" className="card flex min-w-0 flex-[1_1_400px] flex-col">
        <div className="flex flex-col gap-1 border-b border-line px-5 py-[18px]">
          <h2 id="transcript" className="font-display text-lg font-semibold">{t("iv.transcript")}</h2>
          <span className="text-[13px] text-ink-600">{candidate.has_interview_media ? t("iv.transcriptHint") : t("iv.transcriptHintNoMedia")}</span>
        </div>
        <div className="flex max-h-[820px] flex-col overflow-y-auto p-2">
          {segments.map((s, i) => (
            <button key={i} ref={(el) => { lineRefs.current[i] = el; }} type="button" onClick={() => seek(s.start_sec)}
              aria-current={i === current}
              className={`flex w-full gap-2.5 rounded-[10px] p-3 text-left ${i === current ? "bg-brand-50 shadow-[inset_0_0_0_2px_#3538CD]" : "bg-white hover:bg-line-faint"}`}>
              <span className="w-12 flex-none pt-0.5 text-xs font-semibold tabular-nums text-brand">{formatSeconds(s.start_sec)}</span>
              <span className="flex flex-1 flex-col gap-1">
                <span className="text-xs font-bold text-ink-600">{speaker(s.speaker)}</span>
                <span className="text-sm leading-[1.55] text-ink-800">{s.text}</span>
                {s.uncertainty_reasons?.length > 0 && <CheckBadge reasons={s.uncertainty_reasons} />}
              </span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
