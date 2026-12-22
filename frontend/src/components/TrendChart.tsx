import { useEffect, useRef, useState } from "react";
import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";

import { clock } from "../lib/format";
import styles from "./TrendChart.module.css";

export interface TrendSeries {
  name: string;
  /** A CSS custom property, for example "--axis-x". */
  color: string;
  values: readonly (number | null)[];
}

export interface TimeSpan {
  startMs: number;
  endMs: number;
  text?: string;
}

interface Props {
  timesMs: readonly number[];
  series: readonly TrendSeries[];
  unit: string;
  digits?: number;
  height?: number;
  /** Shaded ranges, for example existing labels. */
  spans?: readonly TimeSpan[];
  /** Turns on dragging to select a time range. */
  onSelect?: (span: TimeSpan) => void;
  fromZero?: boolean;
  description: string;
}

const token = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** Line chart over device time. The legend shows the value under the pointer. */
export function TrendChart(props: Props) {
  const { timesMs, series, unit, digits = 3, height = 200, description } = props;
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<uPlot | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  // uPlot lives outside React: its callbacks read the newest props from here.
  const latest = useRef(props);
  useEffect(() => {
    latest.current = props;
  });

  const shape = series.map((s) => `${s.name}|${s.color}`).join();
  const selectable = props.onSelect !== undefined;

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const axis: uPlot.Axis = {
      stroke: token("--ink-soft"),
      font: `12px ${token("--font")}`,
      grid: { stroke: token("--line"), width: 1 },
      ticks: { show: false },
    };
    const plot = new uPlot(
      {
        width: Math.max(element.clientWidth, 100),
        height,
        legend: { show: false },
        padding: [10, 8, 0, 0],
        cursor: {
          y: false,
          points: { size: 8 },
          drag: { x: selectable, y: false, setScale: false },
        },
        scales: {
          x: { time: false },
          y: {
            range: (_, min, max) => {
              const low = latest.current.fromZero ? 0 : min;
              const pad = Math.max((max - low) * 0.12, 10 ** -digits);
              return [latest.current.fromZero ? 0 : low - pad, max + pad];
            },
          },
        },
        axes: [
          { ...axis, size: 28, grid: { show: false }, values: (_, ticks) => ticks.map(clock) },
          { ...axis, size: 62 },
        ],
        series: [
          {},
          ...latest.current.series.map((s) => ({
            stroke: token(s.color),
            width: 2,
            points: { show: false },
          })),
        ],
        hooks: {
          setCursor: [(u) => setHovered(u.cursor.idx ?? null)],
          drawClear: [(u) => drawSpans(u, latest.current.spans ?? [])],
          setSelect: [
            (u) => {
              if (u.select.width < 3) return;
              latest.current.onSelect?.({
                startMs: Math.round(u.posToVal(u.select.left, "x") * 1000),
                endMs: Math.round(u.posToVal(u.select.left + u.select.width, "x") * 1000),
              });
            },
          ],
        },
      },
      toData(latest.current),
      element,
    );
    chart.current = plot;
    const observer = new ResizeObserver(() =>
      plot.setSize({ width: Math.max(element.clientWidth, 100), height }),
    );
    observer.observe(element);
    return () => {
      observer.disconnect();
      plot.destroy();
      chart.current = null;
    };
  }, [shape, height, digits, selectable]);

  useEffect(() => {
    chart.current?.setData(toData({ timesMs, series }));
  }, [timesMs, series, props.spans]); // setData also redraws the spans

  // New spans mean the selection was saved, or a label was deleted.
  useEffect(() => {
    chart.current?.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
  }, [props.spans]);

  const index = hovered !== null && hovered < timesMs.length ? hovered : timesMs.length - 1;
  const time = timesMs[index];

  return (
    <figure>
      <div className={styles.legend}>
        {series.map((s) => {
          const value = s.values[index];
          return (
            <span key={s.name} className={styles.key}>
              <i style={{ background: `var(${s.color})` }} />
              {s.name}
              <strong>{value == null ? "–" : `${value.toFixed(digits)} ${unit}`}</strong>
            </span>
          );
        })}
        {time !== undefined && <span className={styles.key}>at {clock(time / 1000)}</span>}
      </div>
      <div ref={host} className={styles.plot} role="img" aria-label={description} />
    </figure>
  );
}

function toData({ timesMs, series }: Pick<Props, "timesMs" | "series">): uPlot.AlignedData {
  return [timesMs.map((ms) => ms / 1000), ...series.map((s) => [...s.values])];
}

function drawSpans(u: uPlot, spans: readonly TimeSpan[]) {
  const { ctx, bbox } = u;
  ctx.save();
  ctx.beginPath();
  ctx.rect(bbox.left, bbox.top, bbox.width, bbox.height);
  ctx.clip();
  ctx.font = `${12 * devicePixelRatio}px ${token("--font")}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  for (const span of spans) {
    const left = u.valToPos(span.startMs / 1000, "x", true);
    const right = u.valToPos(span.endMs / 1000, "x", true);
    ctx.fillStyle = token("--petrol-soft");
    ctx.fillRect(left, bbox.top, right - left, bbox.height);
    ctx.fillStyle = token("--petrol");
    const edge = devicePixelRatio;
    ctx.fillRect(left, bbox.top, edge, bbox.height);
    ctx.fillRect(right - edge, bbox.top, edge, bbox.height);
    if (span.text) {
      ctx.fillText(span.text, left + 6 * devicePixelRatio, bbox.top + 6 * devicePixelRatio);
    }
  }
  ctx.restore();
}
