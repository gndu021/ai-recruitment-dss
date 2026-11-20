const BASE = "/api/v1";

async function request(path, options) {
  const res = await fetch(BASE + path, options);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" ? body.detail : `${path} failed: ${res.status}`);
  }
  return res.json();
}

const json = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const getActiveRubric = () => request("/rubrics/active");
export const getCandidates = () => request("/candidates");
export const getCandidate = (id) => request(`/candidates/${id}`);
export const simulateScore = (body) => request("/scoring/simulate", json("POST", body));
export const scoreCandidate = (id, ratings) => request(`/candidates/${id}/score`, json("POST", { ratings }));
