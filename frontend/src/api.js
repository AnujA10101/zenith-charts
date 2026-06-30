// Thin API client for the zenith-charts backend.
// In dev, Vite proxies /api -> http://localhost:8200 (see vite.config.js).
const BASE = import.meta.env.VITE_API_BASE || "";

export async function fetchCatalog() {
  const r = await fetch(`${BASE}/api/charts`);
  if (!r.ok) throw new Error(`catalog ${r.status}`);
  return r.json();
}

export async function fetchChart(chartId, ticker) {
  const r = await fetch(
    `${BASE}/api/charts/${chartId}?ticker=${encodeURIComponent(ticker)}`
  );
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw new Error(detail.detail || `chart ${r.status}`);
  }
  return r.json();
}
