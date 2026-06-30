import SourceList from "./SourceList";

// Render a table cell; turn SEC links into clickable anchors.
function Cell({ value }) {
  if (typeof value === "string" && value.startsWith("http")) {
    return <td><a href={value} target="_blank" rel="noreferrer">filing</a></td>;
  }
  return <td>{value}</td>;
}

export default function TableRenderer({ spec }) {
  return (
    <div className="card">
      <h2>{spec.title}</h2>
      <p className="source">Source: {spec.source}</p>
      <table>
        <thead>
          <tr>{spec.columns.map((c) => <th key={c}>{c}</th>)}</tr>
        </thead>
        <tbody>
          {spec.rows.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <Cell key={j} value={cell} />)}</tr>
          ))}
        </tbody>
      </table>
      <SourceList sources={spec.sources} />
      <p className="disclaimer">{spec.disclaimer}</p>
    </div>
  );
}
