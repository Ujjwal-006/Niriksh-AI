"use client";

import React from "react";

export function MonochromeLineChart({
  data,
}: {
  data: { label: string; score: number }[];
}) {
  if (data.length === 0) {
    return (
      <p className="py-8 text-center text-xs text-[var(--pd-text-secondary)]">
        No trend points available.
      </p>
    );
  }

  const width = 460;
  const height = 160;
  const padX = 28;
  const padY = 18;
  const minVal = 50;
  const maxVal = 100;

  const points = data.map((d, idx) => {
    const x =
      data.length === 1
        ? width / 2
        : padX + (idx / (data.length - 1)) * (width - padX * 2);
    const clamped = Math.max(minVal, Math.min(maxVal, d.score));
    const y =
      height - padY - ((clamped - minVal) / (maxVal - minVal)) * (height - padY * 2);
    return { x, y, ...d };
  });

  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");

  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-44 w-full overflow-visible">
        {[60, 75, 90].map((gridVal) => {
          const y =
            height -
            padY -
            ((gridVal - minVal) / (maxVal - minVal)) * (height - padY * 2);
          return (
            <g key={gridVal}>
              <line
                x1={padX}
                y1={y}
                x2={width - padX}
                y2={y}
                stroke="#D2D0D0"
                strokeDasharray="3 3"
              />
              <text x={2} y={y + 3} fontSize="10" fill="#777777">
                {gridVal}
              </text>
            </g>
          );
        })}

        <polyline
          fill="none"
          stroke="#111111"
          strokeWidth="2.2"
          strokeLinejoin="round"
          strokeLinecap="round"
          points={polyline}
        />

        {points.map((p) => (
          <g key={p.label}>
            <circle cx={p.x} cy={p.y} r="4" fill="#111111" stroke="#F0EEEE" strokeWidth="2" />
            <text
              x={p.x}
              y={height - 2}
              textAnchor="middle"
              fontSize="10"
              fill="#777777"
            >
              {p.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export function MonochromeBarChart({
  data,
}: {
  data: { label: string; value: number; subtitle?: string }[];
}) {
  if (data.length === 0) {
    return (
      <p className="py-8 text-center text-xs text-[var(--pd-text-secondary)]">
        No agent metrics available.
      </p>
    );
  }

  return (
    <div className="space-y-3.5">
      {data.map((item) => (
        <div key={item.label} className="space-y-1.5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[var(--pd-text-primary)]">{item.label}</span>
            <span className="tabular-nums text-[var(--pd-text-secondary)]">
              {item.value.toFixed(1)}% {item.subtitle ? `· ${item.subtitle}` : ""}
            </span>
          </div>
          <div className="h-2.5 w-full overflow-hidden rounded-full bg-[var(--pd-input-bg)]">
            <div
              className="h-full rounded-full bg-[var(--pd-primary)] transition-all"
              style={{ width: `${Math.max(4, Math.min(100, item.value))}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

export function MonochromeSentimentChart({
  positive,
  neutral,
  negative,
}: {
  positive: number;
  neutral: number;
  negative: number;
}) {
  const total = positive + neutral + negative;
  if (total === 0) {
    return (
      <p className="py-8 text-center text-xs text-[var(--pd-text-secondary)]">
        No sentiment distribution data yet.
      </p>
    );
  }

  const rows = [
    { label: "Positive", count: positive, shade: "bg-[#111111]" },
    { label: "Neutral", count: neutral, shade: "bg-[#666666]" },
    { label: "Negative / Escalated", count: negative, shade: "bg-[#B91C1C]" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex h-4 w-full overflow-hidden rounded-full bg-[var(--pd-input-bg)]">
        {rows.map((r) =>
          r.count > 0 ? (
            <div
              key={r.label}
              className={r.shade}
              style={{ width: `${(r.count / total) * 100}%` }}
              title={`${r.label}: ${r.count}`}
            />
          ) : null
        )}
      </div>

      <div className="grid grid-cols-3 gap-2">
        {rows.map((r) => (
          <div
            key={r.label}
            className="rounded-[12px] border border-[var(--pd-border)] bg-[var(--pd-input-bg)] p-3"
          >
            <div className="flex items-center gap-1.5">
              <span className={`h-2 w-2 rounded-full ${r.shade}`} />
              <span className="text-[11px] font-medium text-[var(--pd-text-secondary)]">
                {r.label}
              </span>
            </div>
            <p className="mt-1.5 text-lg font-semibold tabular-nums text-[var(--pd-text-primary)]">
              {r.count}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}

export function MonochromeDualTrendChart({
  seriesA,
  seriesB,
  labelA,
  labelB,
}: {
  seriesA: { label: string; value: number }[];
  seriesB: { label: string; value: number }[];
  labelA: string;
  labelB: string;
}) {
  const labels = seriesA.length > 0 ? seriesA.map((s) => s.label) : seriesB.map((s) => s.label);
  if (labels.length === 0) {
    return (
      <p className="py-8 text-center text-xs text-[var(--pd-text-secondary)]">
        No trend data available yet.
      </p>
    );
  }

  const width = 460;
  const height = 160;
  const padX = 28;
  const padY = 18;

  const toPoints = (items: { label: string; value: number }[]) =>
    items.map((d, idx) => {
      const x =
        items.length === 1
          ? width / 2
          : padX + (idx / (items.length - 1)) * (width - padX * 2);
      const clamped = Math.max(0, Math.min(100, d.value));
      const y = height - padY - (clamped / 100) * (height - padY * 2);
      return { x, y, ...d };
    });

  const ptsA = toPoints(seriesA);
  const ptsB = toPoints(seriesB);

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-4 text-[11px] text-[var(--pd-text-secondary)]">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-[#111111]" />
          {labelA}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t-2 border-dashed border-[#666666]" />
          {labelB}
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-44 w-full overflow-visible">
        {[25, 50, 75, 100].map((gridVal) => {
          const y = height - padY - (gridVal / 100) * (height - padY * 2);
          return (
            <g key={gridVal}>
              <line
                x1={padX}
                y1={y}
                x2={width - padX}
                y2={y}
                stroke="#D2D0D0"
                strokeDasharray="3 3"
              />
              <text x={2} y={y + 3} fontSize="10" fill="#777777">
                {gridVal}%
              </text>
            </g>
          );
        })}

        {ptsA.length > 0 && (
          <polyline
            fill="none"
            stroke="#111111"
            strokeWidth="2.2"
            strokeLinejoin="round"
            points={ptsA.map((p) => `${p.x},${p.y}`).join(" ")}
          />
        )}
        {ptsB.length > 0 && (
          <polyline
            fill="none"
            stroke="#666666"
            strokeWidth="2"
            strokeDasharray="5 4"
            strokeLinejoin="round"
            points={ptsB.map((p) => `${p.x},${p.y}`).join(" ")}
          />
        )}

        {ptsA.map((p) => (
          <g key={`a-${p.label}`}>
            <circle cx={p.x} cy={p.y} r="3.5" fill="#111111" />
            <text x={p.x} y={height - 2} textAnchor="middle" fontSize="10" fill="#777777">
              {p.label}
            </text>
          </g>
        ))}
        {ptsB.map((p) => (
          <circle key={`b-${p.label}`} cx={p.x} cy={p.y} r="3" fill="#666666" />
        ))}
      </svg>
    </div>
  );
}
