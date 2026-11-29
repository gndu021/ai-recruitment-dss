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
