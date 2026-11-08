import { voicing } from "@/lib/music";
export function ChordDiagram({
  chord,
  small = false,
}: {
  chord: string;
  small?: boolean;
}) {
  const frets = voicing(chord);
  if (!frets)
    return (
      <div className="no-diagram">
        {chord === "N" ? "No chord" : "No voicing available"}
      </div>
    );
  const played = frets.filter((f) => f > 0),
    min = Math.min(...played),
    start = Math.max(...played) > 4 ? min : 1;
  return (
    <svg
      className={small ? "chord-diagram small" : "chord-diagram"}
      viewBox="0 0 150 162"
      role="img"
      aria-label={`${chord} guitar shape. Low E to high E: ${frets.map((f) => (f < 0 ? "muted" : f === 0 ? "open" : `fret ${f}`)).join(", ")}`}
    >
      {[0, 1, 2, 3, 4].map((f) => (
        <line
          key={"f" + f}
          x1="29"
          x2="129"
          y1={34 + f * 25}
          y2={34 + f * 25}
          stroke={f === 0 && start === 1 ? "#ddd9ee" : "#4a4660"}
          strokeWidth={f === 0 && start === 1 ? 4 : 1}
        />
      ))}
      {frets.map((f, i) => (
        <g key={i}>
          <line
            x1={29 + i * 20}
            x2={29 + i * 20}
            y1="34"
            y2="134"
            stroke="#777185"
            strokeWidth={1.6 - i * 0.15}
          />
          {f <= 0 ? (
            <text
              x={29 + i * 20}
              y="23"
              textAnchor="middle"
              fill="#b6b0c8"
              fontSize="14"
            >
              {f < 0 ? "×" : "○"}
            </text>
          ) : (
            <circle
              cx={29 + i * 20}
              cy={34 + (f - start + 0.5) * 25}
              r="7"
              fill="#b4a1ff"
            />
          )}
          <text
            x={29 + i * 20}
            y="153"
            textAnchor="middle"
            fill="#78748b"
            fontSize="10"
          >
            {["E", "A", "D", "G", "B", "e"][i]}
          </text>
        </g>
      ))}
      {start > 1 && (
        <text x="12" y="51" fill="#b6b0c8" fontSize="12">
          {start}
        </text>
      )}
    </svg>
  );
}
