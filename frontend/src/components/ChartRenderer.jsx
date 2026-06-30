import {
  ResponsiveContainer, BarChart, Bar, LineChart, Line, AreaChart, Area,
  XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from "recharts";
import SourceList from "./SourceList";

const COLORS = ["#2563eb", "#16a34a", "#d97706", "#9333ea", "#dc2626"];

// USD axis abbreviation: 383285000000 -> "$383B"
function abbrev(v, unit) {
  if (v == null) return "";
  if (unit === "%") return `${v}%`;
  const a = Math.abs(v);
  const s = v < 0 ? "-" : "";
  if (a >= 1e12) return `${s}$${(a / 1e12).toFixed(1)}T`;
  if (a >= 1e9) return `${s}$${(a / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(1)}M`;
  return `${s}$${a}`;
}

// Turn a ChartSpec into Recharts' row format:
// labels:["2021","2022"], series:[{label:"Revenue",data:[1,2]}]
//   -> [{name:"2021", Revenue:1}, {name:"2022", Revenue:2}]
function toRows(spec) {
  return spec.labels.map((label, i) => {
    const row = { name: label };
    spec.series.forEach((s) => { row[s.label] = s.data[i]; });
    return row;
  });
}

export default function ChartRenderer({ spec }) {
  const rows = toRows(spec);
  const fmt = (v) => abbrev(v, spec.unit);

  const common = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke="#2a2f3a" />
      <XAxis dataKey="name" stroke="#9aa3b2" fontSize={12} />
      <YAxis stroke="#9aa3b2" fontSize={12} tickFormatter={fmt} width={60} />
      <Tooltip
        formatter={fmt}
        contentStyle={{ background: "#181b22", border: "1px solid #2a2f3a", borderRadius: 8 }}
      />
      {spec.series.length > 1 && <Legend />}
    </>
  );

  return (
    <div className="card">
      <h2>{spec.title}</h2>
      <p className="source">Source: {spec.source}</p>
      <ResponsiveContainer width="100%" height={360}>
        {spec.chart_type === "bar" ? (
          <BarChart data={rows}>
            {common}
            {spec.series.map((s, i) => (
              <Bar key={s.label} dataKey={s.label} fill={s.color || COLORS[i % COLORS.length]} />
            ))}
          </BarChart>
        ) : spec.chart_type === "area" ? (
          <AreaChart data={rows}>
            {common}
            {spec.series.map((s, i) => (
              <Area key={s.label} dataKey={s.label} stroke={s.color || COLORS[i % COLORS.length]}
                    fill={s.color || COLORS[i % COLORS.length]} fillOpacity={0.2} />
            ))}
          </AreaChart>
        ) : (
          <LineChart data={rows}>
            {common}
            {spec.series.map((s, i) => (
              <Line key={s.label} dataKey={s.label} stroke={s.color || COLORS[i % COLORS.length]}
                    dot={false} connectNulls />
            ))}
          </LineChart>
        )}
      </ResponsiveContainer>
      {spec.notes && <p className="disclaimer">{spec.notes}</p>}
      <SourceList sources={spec.sources} />
      <p className="disclaimer">{spec.disclaimer}</p>
    </div>
  );
}
