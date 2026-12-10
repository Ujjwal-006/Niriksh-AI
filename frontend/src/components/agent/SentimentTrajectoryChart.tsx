"use client";

import React from "react";
import type { SentimentTrajectoryPoint } from "@/types";

export function SentimentTrajectoryChart({
  points,
}: {
  points: SentimentTrajectoryPoint[];
}) {
  if (!points || points.length === 0) {
    return (
      <p className="py-3 text-xs text-[var(--pd-text-secondary)]">
        No customer turns yet. Trajectory updates live as turns arrive.
      </p>
    );
  }

  const width = 260;
  const height = 84;
  const padX = 16;
  const padY = 14;

  const coords = points.map((p, idx) => {
    const x =
      points.length === 1
        ? width / 2
        : padX + (idx / (points.length - 1)) * (width - padX * 2);
    const clamped = Math.max(-1, Math.min(1, p.score));
    // Map +1 to top (padY), -1 to bottom (height - padY)
    const y = padY + ((1 - clamped) / 2) * (height - padY * 2);
    return { x, y, ...p };
  });

  const polyline = coords.map((c) => `${c.x},${c.y}`).join(" ");
  const midY = height / 2;

  return (
    <div className="space-y-2">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-20 w-full overflow-visible">
        <line
          x1={padX}
          y1={midY}
          x2={width - padX}
          y2={midY}
          stroke="#D2D0D0"
          strokeDasharray="3 3"
        />
        <polyline
          fill="none"
          stroke="#111111"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={polyline}
        />
        {coords.map((c) => (
          <circle
            key={c.turn}
            cx={c.x}
            cy={c.y}
            r="4"
            fill={c.score <= -0.25 ? "#B91C1C" : "#111111"}
            stroke="#F0EEEE"
            strokeWidth="1.5"
          >
            <title>{`Turn ${c.turn}: ${c.sentiment} (${c.score}) · ${c.intent}`}</title>
          </circle>
        ))}
      </svg>

      <div className="flex flex-wrap gap-1.5">
        {points.map((pt) => (
          <span
            key={pt.turn}
            className="rounded-full border border-[var(--pd-border)] bg-[var(--pd-input-bg)] px-2 py-0.5 text-[10px] text-[var(--pd-text-secondary)]"
          >
            T{pt.turn}: <strong className="text-[var(--pd-text-primary)]">{pt.sentiment}</strong>
          </span>
        ))}
      </div>
    </div>
  );
}
