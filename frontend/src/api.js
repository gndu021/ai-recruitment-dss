const BASE = "/api";

async function request(path, options) {
  const res = await fetch(BASE + path, options);
  if (!res.ok) throw new Error(`${path} failed: ${res.status}`);
  return res.json();
}

export const getRubric = () => request("/rubric");
export const getCandidates = () => request("/candidates");
export const score = (body) =>
  request("/score", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
