import { useMemo } from "react";

import type { Trend } from "../api/types";
import { TrendChart } from "./TrendChart";
import type { TimeSpan } from "./TrendChart";

interface Props {
  trend: Trend;
  height?: number;
  spans?: readonly TimeSpan[];
  onSelect?: (span: TimeSpan) => void;
}

export function RmsChart({ trend, height, spans, onSelect }: Props) {
  const { points } = trend;
  const timesMs = useMemo(() => points.map((p) => p.ts_ms), [points]);
  const series = useMemo(
    () => [
      { name: "X", color: "--axis-x", values: points.map((p) => p.rms_g[0]) },
      { name: "Y", color: "--axis-y", values: points.map((p) => p.rms_g[1]) },
      { name: "Z", color: "--axis-z", values: points.map((p) => p.rms_g[2]) },
    ],
    [points],
  );
  return (
    <TrendChart
      timesMs={timesMs}
      series={series}
      unit="g"
      fromZero
      description="Vibration RMS in g over device time, one line per axis"
      {...(height !== undefined && { height })}
      {...(spans && { spans })}
      {...(onSelect && { onSelect })}
    />
  );
}

export function TemperatureChart({ trend, height }: Pick<Props, "trend" | "height">) {
  const { points } = trend;
  const timesMs = useMemo(() => points.map((p) => p.ts_ms), [points]);
  const series = useMemo(
    () => [{ name: "Board", color: "--petrol", values: points.map((p) => p.temp_c) }],
    [points],
  );
  return (
    <TrendChart
      timesMs={timesMs}
      series={series}
      unit="°C"
      digits={1}
      description="Board temperature in °C over device time"
      {...(height !== undefined && { height })}
    />
  );
}
