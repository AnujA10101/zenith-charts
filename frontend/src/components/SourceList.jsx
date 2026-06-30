// Collapsible provenance panel — every number traceable to its SEC filing.
// Renders the `sources` array (SourceRef) attached to a ChartSpec / TableSpec.
export default function SourceList({ sources }) {
  if (!sources || sources.length === 0) return null;
  return (
    <details className="sources">
      <summary>Sources ({sources.length})</summary>
      <ul>
        {sources.map((s, i) => (
          <li key={i}>
            <span className="src-label">{s.label}</span>
            {s.filed && <span className="src-meta"> · filed {s.filed}</span>}
            {s.concept && <span className="src-meta"> · {s.concept}</span>}
            {s.url && s.url !== "—" && (
              <>
                {" · "}
                <a href={s.url} target="_blank" rel="noreferrer">filing</a>
              </>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
