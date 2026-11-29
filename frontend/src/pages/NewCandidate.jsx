import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { analyzeInterview, createCandidate, parseCv } from "../api.js";
import Dropzone from "../components/Dropzone.jsx";
import { PageHeader } from "../components/Layout.jsx";
import { useI18n } from "../i18n.jsx";

const CV_MAX_MB = 10;
const REC_MAX_MB = 500;
const CV_ACCEPT = ".pdf,.txt,application/pdf,text/plain";
const REC_ACCEPT = "audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.oga,.flac,.webm,.mp4,.mov,.mkv";
const IDLE = { state: "idle", progress: 0, phase: null, error: null, started: null };

const UploadIcon = () => (
  <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
    <polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" /></svg>
);
const VideoIcon = () => (
  <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
    strokeLinecap="round" strokeLinejoin="round"><polygon points="23 7 16 12 23 17 23 7" /><rect x="1" y="5" width="15" height="14" rx="2" /></svg>
);

function Section({ id, title, badge, children, className = "" }) {
  return (
    <section aria-labelledby={id} className={`card flex flex-col gap-[18px] p-6 ${className}`}>
      <h2 id={id} className="font-display text-lg font-semibold">{title} {badge}</h2>
      {children}
    </section>
  );
}

function JobRow({ title, job, hint, now }) {
  const { t } = useI18n();
  const running = job.state === "running";
  const pct = Math.round(job.progress * 100);
  const stateText = {
    idle: t("new.state.idle"), done: t("new.state.done"), skipped: t("new.state.skipped"), error: t("new.state.error"),
    running: job.phase === "upload" && pct < 100 ? t("new.state.uploading", { p: pct })
      : t("new.state.processing", { s: Math.max(0, Math.round((now - (job.started || now)) / 1000)) }),
  }[job.state];
  const bar = job.state === "done" ? 100 : running ? (job.phase === "upload" && pct < 100 ? pct : 100) : 0;
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-line-soft p-3.5">
      <div className="flex items-center gap-2.5">
        {running && <span aria-hidden="true" className="h-[18px] w-[18px] flex-none animate-spin rounded-full border-[3px] border-brand-50 border-t-brand" />}
        {job.state === "done" && <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#1849A9" strokeWidth="3"
          strokeLinecap="round" strokeLinejoin="round"><polyline points="20 6 9 17 4 12" /></svg>}
        {job.state === "error" && <span aria-hidden="true" className="flex h-[18px] w-[18px] flex-none items-center justify-center rounded-full bg-warn text-[11px] font-bold text-white">!</span>}
        {(job.state === "idle" || job.state === "skipped") && <span aria-hidden="true" className="h-[18px] w-[18px] flex-none rounded-full border-2 border-dashed border-ink-400" />}
        <span className="flex-1 text-sm font-semibold">{title}</span>
        <span className={`text-xs font-semibold ${job.state === "error" ? "text-warn" : "text-ink-600"}`}>{stateText}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded bg-line-soft">
        <div className={`h-full rounded ${running && job.phase !== "upload" ? "animate-pulse bg-brand" : "bg-brand"}`} style={{ width: `${bar}%` }} />
      </div>
      {job.error ? <span role="alert" className="text-xs font-semibold text-warn">{job.error}</span>
        : <span className="text-xs text-ink-600">{hint}</span>}
    </div>
  );
}

export default function NewCandidate() {
  const { t } = useI18n();
  const [consent, setConsent] = useState(false);
  const [tried, setTried] = useState(false);
  const [cvFile, setCvFile] = useState(null);
  const [extractor, setExtractor] = useState("rule_based");
  const [mode, setMode] = useState("rec");
  const [recFile, setRecFile] = useState(null);
  const [transcript, setTranscript] = useState("");
  const [fileError, setFileError] = useState(null);
  const [candidate, setCandidate] = useState(null);
  const [jobs, setJobs] = useState({ create: IDLE, cv: IDLE, interview: IDLE });
  const [now, setNow] = useState(Date.now());

  const running = Object.values(jobs).some((j) => j.state === "running");
  const started = jobs.create.state !== "idle";
  const failed = Object.values(jobs).some((j) => j.state === "error");
  const finished = started && !running && !failed;

  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    const warn = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => { clearInterval(timer); window.removeEventListener("beforeunload", warn); };
  }, [running]);

  const setJob = (key, patch) => setJobs((js) => ({ ...js, [key]: { ...js[key], ...patch } }));

  const chooseFile = (setter, maxMb) => (file) => {
    setFileError(null);
    if (file && file.size > maxMb * 1024 * 1024) { setFileError(t("new.tooLarge", { max: maxMb })); return; }
    setter(file);
  };

  const missing = !cvFile ? t("new.cv.missing")
    : mode === "rec" && !recFile ? t("new.iv.missing")
      : mode === "text" && !transcript.trim() ? t("new.iv.textMissing") : null;

  // Known backend messages (English) -> localised text; anything else is shown as sent.
  const KNOWN = [["Could not read the PDF", "err.pdf"], ["No text found in the CV", "err.noText"],
    ["Unsupported file type", "err.type"], ["Text CV must be UTF-8", "err.utf8"], ["Uploaded file is empty", "err.empty"],
    ["Could not read the recording", "err.recording"], ["No speech was recognised", "err.noSpeech"],
    ["No '[HH:MM:SS]", "err.transcript"], ["Whisper transcription failed", "err.whisper"]];
  const errorText = (err) => {
    if (err.status === 503) return t("new.err.stt");
    if (err.status === 0) return t("new.err.network");
    if (err.status === 413) return t("new.tooLarge", { max: REC_MAX_MB });
    const known = KNOWN.find(([prefix]) => err.message.startsWith(prefix));
    return known ? t(known[1]) : err.message;
  };

  // Steps run one after another; a failed step can be retried without repeating finished ones.
  const run = async () => {
    if (!consent) { setTried(true); return; }
    if (missing) return;
    let current = candidate;
    try {
      if (!current) {
        setJob("create", { state: "running", phase: "process", started: Date.now(), error: null });
        current = await createCandidate();
        setCandidate(current);
        setJob("create", { state: "done" });
      }
      if (jobs.cv.state !== "done") {
        setJob("cv", { state: "running", phase: "upload", progress: 0, started: Date.now(), error: null });
        await parseCv(current.id, { file: cvFile, extractor },
          (f) => setJob("cv", f >= 1 ? { progress: 1, phase: "process", started: Date.now() } : { progress: f }));
        setJob("cv", { state: "done" });
      }
      if (mode === "none") {
        setJob("interview", { state: "skipped" });
      } else if (jobs.interview.state !== "done") {
        setJob("interview", { state: "running", phase: mode === "rec" ? "upload" : "process", progress: 0, started: Date.now(), error: null });
        await analyzeInterview(current.id, mode === "rec" ? { file: recFile } : { text: transcript },
          (f) => setJob("interview", f >= 1 ? { progress: 1, phase: "process", started: Date.now() } : { progress: f }));
        setJob("interview", { state: "done" });
      }
    } catch (err) {
      setJobs((js) => {
        const key = Object.keys(js).find((k) => js[k].state === "running") || "create";
        return { ...js, [key]: { ...js[key], state: "error", error: errorText(err) } };
      });
    }
  };

  const reset = () => {
    setConsent(false); setTried(false); setCvFile(null); setExtractor("rule_based"); setMode("rec");
    setRecFile(null); setTranscript(""); setFileError(null); setCandidate(null);
    setJobs({ create: IDLE, cv: IDLE, interview: IDLE });
  };

  // After a failure only the failed step's inputs can be changed; finished steps stay locked.
  const locked = started;
  const lockCv = started && jobs.cv.state !== "error";
  const lockInterview = started && jobs.interview.state !== "error";
  const readerName = t(`new.reader.${extractor}`);
  const badge = (key, warn) => (
    <span className={`font-sans text-xs ${warn ? "font-semibold text-warn" : "font-medium text-ink-600"}`}>{t(key)}</span>
  );

  return (
    <>
      <div className="flex flex-col gap-2">
        <Link to="/" className="self-start text-sm font-semibold text-ink-600 no-underline">{t("common.back")}</Link>
        <PageHeader title={t("new.title")}
          subtitle={candidate ? t("new.assigned", { code: candidate.anonymized_code }) : t("new.subtitle")} />
      </div>

      <div className="flex flex-wrap items-start gap-6">
        <form onSubmit={(e) => { e.preventDefault(); run(); }} className="flex min-w-0 flex-[999_1_560px] flex-col gap-5">
          <Section id="consent" title={t("new.consent.title")} badge={badge("new.required", true)}
            className={tried && !consent ? "!border-2 !border-warn" : ""}>
            <label className="flex cursor-pointer items-start gap-3 text-sm leading-relaxed">
              <input type="checkbox" checked={consent} disabled={locked}
                onChange={(e) => { setConsent(e.target.checked); setTried(false); }}
                className="mt-0.5 h-5 w-5 flex-none accent-brand" />
              <span>{t("new.consent.text")}</span>
            </label>
            {tried && !consent && <p role="alert" className="text-[13px] font-semibold text-warn">{t("new.consent.error")}</p>}
          </Section>

          <Section id="cv" title={t("new.cv.title")} badge={badge("new.required", true)}>
            <Dropzone file={cvFile} onFile={chooseFile(setCvFile, CV_MAX_MB)} accept={CV_ACCEPT} disabled={lockCv}
              title={t("new.cv.drop")} hint={t("new.cv.hint")} buttonLabel={t("new.choose")} icon={<UploadIcon />} />
            <fieldset className="flex flex-col gap-2.5" disabled={lockCv}>
              <legend className="pb-2.5 text-sm font-semibold">{t("new.reader")}</legend>
              <div className="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-3">
                {["rule_based", "llm"].map((id) => (
                  <label key={id} className={`flex cursor-pointer items-start gap-3 rounded-xl p-4 ${
                    extractor === id ? "border-2 border-brand bg-brand-25" : "border border-line-strong bg-white"}`}>
                    <input type="radio" name="extractor" checked={extractor === id} onChange={() => setExtractor(id)}
                      className="mt-0.5 h-[18px] w-[18px] flex-none accent-brand" />
                    <span className="flex flex-col gap-1">
                      <span className="text-sm font-semibold">{t(`new.reader.${id}`)}</span>
                      <span className="text-[13px] leading-normal text-ink-600">{t(`new.reader.${id}.desc`)}</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
          </Section>

          <Section id="interview" title={t("new.iv.title")} badge={badge("new.optional", false)}>
            <div role="group" aria-label={t("new.iv.mode")} className="flex flex-wrap gap-2">
              {["rec", "text", "none"].map((id) => (
                <button key={id} type="button" aria-pressed={mode === id} disabled={lockInterview} onClick={() => setMode(id)}
                  className={`h-10 rounded-full border px-3.5 text-[13px] font-semibold disabled:cursor-not-allowed ${
                    mode === id ? "border-ink bg-ink text-white" : "border-line-strong bg-white text-ink-700"}`}>
                  {t(`new.iv.${id}`)}
                </button>
              ))}
            </div>
            {mode === "rec" && (
              <Dropzone file={recFile} onFile={chooseFile(setRecFile, REC_MAX_MB)} accept={REC_ACCEPT} disabled={lockInterview} tone="neutral"
                title={t("new.iv.drop")} hint={t("new.iv.hint")} buttonLabel={t("new.iv.choose")} icon={<VideoIcon />} />
            )}
            {mode === "text" && (
              <div className="flex flex-col gap-1.5">
                <label htmlFor="transcript" className="text-sm font-semibold">{t("new.iv.textLabel")}</label>
                <textarea id="transcript" rows={8} value={transcript} disabled={lockInterview} onChange={(e) => setTranscript(e.target.value)}
                  placeholder={"[00:12] Görüşmeci: …\n[00:25] Aday: …"}
                  className="resize-y rounded-[10px] border border-line-strong p-3 font-mono text-sm leading-relaxed text-ink" />
                <span className="text-xs text-ink-600">{t("new.iv.textHint")}</span>
              </div>
            )}
            {mode === "none" && (
              <p className="rounded-[10px] border border-line-soft bg-[#F9FAFB] px-3.5 py-3 text-[13px] leading-normal text-ink-700">{t("new.iv.noneText")}</p>
            )}
          </Section>

          {fileError && <p role="alert" className="text-sm font-semibold text-warn">{fileError}</p>}

          {!started && (
            <div className="flex flex-wrap items-center justify-end gap-3">
              {(!consent || missing) && (
                <span className="mr-auto text-[13px] text-ink-600">{!consent ? t("new.needConsent") : missing}</span>
              )}
              <Link to="/" className="btn-secondary no-underline">{t("new.cancel")}</Link>
              <button type="submit" disabled={!consent || !!missing} className="btn-primary">{t("new.start")}</button>
            </div>
          )}
        </form>

        <aside aria-labelledby="progress" className="card flex min-w-0 flex-[1_1_340px] flex-col gap-[18px] p-6">
          <h2 id="progress" className="font-display text-lg font-semibold">{t("new.status")}</h2>
          <div aria-live="polite" className="flex flex-col gap-4">
            <JobRow title={t(jobs.create.state === "done" ? "new.done.create" : "new.job.create")} job={jobs.create} hint="" now={now} />
            <JobRow title={t(jobs.cv.state === "done" ? "new.done.cv" : "new.job.cv", { reader: readerName })} job={jobs.cv}
              hint={t("new.hint.cv")} now={now} />
            <JobRow title={mode === "none" ? t("new.job.none") : t(`new.${jobs.interview.state === "done" ? "done" : "job"}.${mode}`)} job={mode === "none" && started ? { ...jobs.interview, state: "skipped" } : jobs.interview}
              hint={t(`new.hint.${mode}`)} now={now} />
          </div>
          {failed && candidate && <p className="text-[13px] leading-normal text-ink-700">{t("new.err.partial", { code: candidate.anonymized_code })}</p>}
          {failed && <p className="text-[13px] text-ink-600">{t("new.fixAndRetry")}</p>}
          {failed && <button type="button" onClick={run} disabled={!!missing} className="btn-primary">{t("new.retry")}</button>}
          {candidate && !running && (finished || failed) && (
            <Link to={`/candidates/${candidate.id}`} className={`${finished ? "btn-primary" : "btn-secondary"} no-underline`}>{t("new.goDetail")}</Link>
          )}
          {finished && <button type="button" onClick={reset} className="btn-secondary">{t("new.another")}</button>}
          <p className="text-xs leading-normal text-ink-600">{running ? t("new.leaveWarn") : t("new.stay")}</p>
        </aside>
      </div>
    </>
  );
}
