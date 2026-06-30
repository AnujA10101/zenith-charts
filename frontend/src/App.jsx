import { useEffect, useState } from "react";
import { fetchCatalog, fetchChart } from "./api";
import ChartRenderer from "./components/ChartRenderer";
import TableRenderer from "./components/TableRenderer";

export default function App() {
  const [catalog, setCatalog] = useState([]);
  const [ticker, setTicker] = useState("AAPL");
  const [active, setActive] = useState("revenue_trend");
  const [result, setResult] = useState(null);
  const [status, setStatus] = useState("idle"); // idle | loading | error
  const [error, setError] = useState("");

  // load the chart menu once
  useEffect(() => {
    fetchCatalog().then(setCatalog).catch((e) => setError(String(e)));
  }, []);

  async function load(chartId, sym) {
    setStatus("loading");
    setError("");
    setResult(null);
    try {
      const data = await fetchChart(chartId, sym);
      setResult(data);
      setStatus("idle");
    } catch (e) {
      setError(String(e.message || e));
      setStatus("error");
    }
  }

  useEffect(() => {
    if (catalog.length) load(active, ticker);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog.length]);

  function onPick(chartId) {
    setActive(chartId);
    load(chartId, ticker);
  }

  function onSubmit(e) {
    e.preventDefault();
    load(active, ticker);
  }

  return (
    <div className="app">
      <h1>Zenith Charts</h1>
      <p className="sub">
        Fundamentals from SEC EDGAR · prices from FMP. Numbers come straight from
        filings — never generated.
      </p>

      <form className="controls" onSubmit={onSubmit}>
        <input
          type="text"
          value={ticker}
          onChange={(e) => setTicker(e.target.value.toUpperCase())}
          placeholder="Ticker (e.g. AAPL)"
        />
        <button className="chip" type="submit">Load</button>
      </form>

      <div className="chips">
        {catalog.map((c) => (
          <button
            key={c.chart_id}
            className={`chip ${active === c.chart_id ? "active" : ""}`}
            onClick={() => onPick(c.chart_id)}
          >
            {c.label}
          </button>
        ))}
      </div>

      {status === "loading" && <div className="state">Loading {ticker}…</div>}
      {status === "error" && <div className="state">⚠ {error}</div>}

      {result && result.format === "chart" && <ChartRenderer spec={result} />}
      {result && result.format === "table" && <TableRenderer spec={result} />}
      {result && result.format === "empty" && (
        <div className="state">{result.message}</div>
      )}
    </div>
  );
}
