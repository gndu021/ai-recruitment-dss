const BASE = "/api/v1";

// JWT from POST /auth/login. Every endpoint except login requires it (backend AUTH_REQUIRED_FOR_READS).
let authToken = null;
export const setAuthToken = (token) => { authToken = token; };

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}), ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}) };
  const res = await fetch(BASE + path, { ...options, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    if (res.status === 401 && authToken) window.dispatchEvent(new Event("auth:expired"));
    const detail = typeof body.detail === "string" ? body.detail : `${path} failed: ${res.status}`;
    throw new ApiError(detail, res.status);
  }
  return res.json();
}

const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const login = (username, password) => request("/auth/login", json("POST", { username, password }));
export const getMe = () => request("/auth/me");
export const getActiveRubric = () => request("/rubrics/active");
export const getCandidates = () => request("/candidates");
export const getCandidate = (id) => request(`/candidates/${id}`);
export const simulateScore = (body) => request("/scoring/simulate", json("POST", body));
export const scoreCandidate = (id, ratings) => request(`/candidates/${id}/score`, json("POST", { ratings }));

export const createCandidate = () => request("/candidates", json("POST", { consent_verified: true }));

/**
 * multipart/form-data POST with upload progress (fetch cannot report it).
 * onProgress(fraction 0..1) is called while the body is uploaded; afterwards the server works
 * (CV parsing, ffmpeg + Whisper) until the response arrives.
 */
function upload(path, fields, onProgress) {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    Object.entries(fields).forEach(([k, v]) => { if (v != null && v !== "") form.append(k, v); });
    const xhr = new XMLHttpRequest();
    xhr.open("POST", BASE + path);
    if (authToken) xhr.setRequestHeader("Authorization", `Bearer ${authToken}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    xhr.upload.onload = () => onProgress && onProgress(1);
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch { /* non-JSON error page */ }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(body);
      if (xhr.status === 401 && authToken) window.dispatchEvent(new Event("auth:expired"));
      reject(new ApiError(typeof body.detail === "string" ? body.detail : `${path} failed: ${xhr.status}`, xhr.status));
    };
    xhr.onerror = () => reject(new ApiError("network", 0));
    xhr.send(form);
  });
}

export const parseCv = (id, { file, text, extractor }, onProgress) =>
  upload(`/candidates/${id}/parse-cv`, { file, cv_text: text, extractor }, onProgress);

export const analyzeInterview = (id, { file, text }, onProgress) =>
  upload(`/candidates/${id}/analyze-interview`, { file, transcript_text: text }, onProgress);

export const getHistory = (id) => request(`/candidates/${id}/history`);
export const overrideScore = (id, body) => request(`/candidates/${id}/override`, json("PATCH", body));
/** KVKK erasure: body { anonymized_code (typed again to confirm), reason }. Irreversible. */
export const eraseCandidate = (id, body) => request(`/candidates/${id}`, json("DELETE", body));

/** The recording needs the Authorization header, so it is fetched as a blob for <audio>/<video>. */
export async function getInterviewMediaUrl(id) {
  const res = await fetch(`${BASE}/candidates/${id}/interview-media`,
    { headers: authToken ? { Authorization: `Bearer ${authToken}` } : {} });
  if (!res.ok) throw new ApiError(`interview-media failed: ${res.status}`, res.status);
  const blob = await res.blob();
  return { url: URL.createObjectURL(blob), type: blob.type };
}

// Reviewer study (participants are hr_reviewer accounts; plan with `python -m app.trial plan`)
export const getTrialSessions = () => request("/trial/sessions");
export const getTrialSession = (id) => request(`/trial/sessions/${id}`);
export const startTrialSession = (id) => request(`/trial/sessions/${id}/start`, { method: "POST" });
export const submitTrialSession = (id, ratings) => request(`/trial/sessions/${id}/submit`, json("POST", { ratings }));

export const getRubricHistory = () => request("/rubrics");
export const updateWeights = (body) => request("/rubrics/active", json("PUT", body));
export const sensitivity = (body) => request("/scoring/sensitivity", json("POST", body));
export const getAuditActors = () => request("/audit-logs/actors");
export const getAuditLogs = (params) => {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== "" && v !== "all"));
  return request(`/audit-logs?${qs}`);
};
