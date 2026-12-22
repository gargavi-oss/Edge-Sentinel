import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import type { PointerEvent } from "react";

import { AXES } from "../api/types";
import type { Axis, Spectrum, SpectrumHistory } from "../api/types";
import { clock, hertz } from "../lib/format";
import { RAMP_GRADIENT, energyRange, rampColor } from "../lib/ramp";
import styles from "./Waterfall.module.css";

/** Band numbers whose lower edge is printed beside the rows. */
const LABELLED_BANDS = [0, 8, 14, 20, 26] as const;

interface Cell {
  axis: Axis;
  band: number;
  value: number;
  /** Undefined for the "now" bars. */
  timeMs?: number;
}

interface Props {
  history: SpectrumHistory;
  bandEdgesHz: readonly number[];
  /** Adds bars whose rows line up with the heat map. */
  latest?: Spectrum;
}

/**
 * Band energy over time for the three axes. Every band gets the same height: the
 * eight fine bands below 208 Hz carry the shaft harmonics and must stay readable.
 */
export function Waterfall({ history, bandEdgesHz, latest }: Props) {
  const [cell, setCell] = useState<Cell | null>(null);
  const range = useMemo(
    () => energyRange(AXES.flatMap((axis) => history.log2_energy[axis])),
    [history],
  );
  const times = history.times_ms;
  const first = times[0] ?? 0;
  const last = times.at(-1) ?? 0;

  return (
    <figure onPointerLeave={() => setCell(null)}>
      <div className={styles.header}>
        <span className={styles.readout}>
          {cell ? (
            <>
              <strong>{cell.value.toFixed(1)}</strong> on {cell.axis.toUpperCase()},{" "}
              {hertz(bandEdgesHz[cell.band] ?? 0)} to {hertz(bandEdgesHz[cell.band + 1] ?? 0)}
              {cell.timeMs === undefined ? ", now" : `, at ${clock(cell.timeMs / 1000)}`}
            </>
          ) : (
            "Point at the map to read a value."
          )}
        </span>
        <span className={styles.scale}>
          Band energy, log2(1 + counts²) {range[0]}
          <i style={{ background: RAMP_GRADIENT }} />
          {range[1]}
        </span>
      </div>
      <div className={`${styles.rows} ${latest ? styles.withBars : ""}`}>
        {latest && (
          <>
            <span />
            <span className={styles.columnTitle}>Over time</span>
            <span className={`${styles.columnTitle} ${styles.barsTitle}`}>Now</span>
          </>
        )}
        {AXES.map((axis) => (
          <Fragment key={axis}>
            <div className={styles.labels}>
              <strong>{axis.toUpperCase()}</strong>
              {LABELLED_BANDS.map((band) => (
                <span key={band} style={{ bottom: `${(band / 31) * 100}%` }}>
                  {hertz(bandEdgesHz[band] ?? 0).replace(".00", "")}
                </span>
              ))}
            </div>
            <HeatMap
              axis={axis}
              columns={history.log2_energy[axis]}
              times={times}
              bucketMs={history.bucket_ms}
              range={range}
              onCell={setCell}
            />
            {latest && (
              <Bars
                axis={axis}
                values={latest.log2_energy[axis]}
                range={range}
                onCell={setCell}
              />
            )}
          </Fragment>
        ))}
        <span />
        <div className={styles.timeAxis}>
          <span>{clock(first / 1000)}</span>
          <span>Device time</span>
          <span>{clock(last / 1000)}</span>
        </div>
      </div>
    </figure>
  );
}

interface HeatMapProps {
  axis: Axis;
  columns: readonly (readonly number[])[];
  times: readonly number[];
  bucketMs: number;
  range: readonly [number, number];
  onCell: (cell: Cell | null) => void;
}

/** One pixel per cell, enlarged by CSS. Gaps in the data stay empty. */
function HeatMap({ axis, columns, times, bucketMs, range, onCell }: HeatMapProps) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const first = times[0] ?? 0;
  const last = times.at(-1) ?? 0;
  const width = Math.round((last - first) / bucketMs) + 1;
  const bands = columns[0]?.length ?? 31;

  const slots = useMemo(() => {
    const filled = new Array<number | undefined>(width).fill(undefined);
    times.forEach((time, index) => {
      filled[Math.min(width - 1, Math.round((time - first) / bucketMs))] = index;
    });
    // Bucket and packet periods differ slightly; bridge single empty slots only.
    return filled.map((index, x) => index ?? (filled[x + 1] === undefined ? undefined : filled[x - 1]));
  }, [times, first, bucketMs, width]);

  useEffect(() => {
    const context = canvas.current?.getContext("2d");
    if (!context) return;
    const image = context.createImageData(width, bands);
    const [low, high] = range;
    slots.forEach((index, x) => {
      const column = index === undefined ? undefined : columns[index];
      column?.forEach((value, band) => {
        const offset = ((bands - 1 - band) * width + x) * 4;
        image.data.set([...rampColor((value - low) / (high - low)), 255], offset);
      });
    });
    context.putImageData(image, 0, 0);
  }, [slots, columns, bands, width, range]);

  const onPointerMove = (event: PointerEvent<HTMLCanvasElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const x = Math.floor(((event.clientX - box.left) / box.width) * width);
    const band = bands - 1 - Math.floor(((event.clientY - box.top) / box.height) * bands);
    const index = slots[x];
    const value = index === undefined ? undefined : columns[index]?.[band];
    const timeMs = index === undefined ? undefined : times[index];
    onCell(value === undefined || timeMs === undefined ? null : { axis, band, value, timeMs });
  };

  return (
    <canvas
      ref={canvas}
      width={width}
      height={bands}
      className={styles.canvas}
      onPointerMove={onPointerMove}
      role="img"
      aria-label={`Band energy over time on axis ${axis.toUpperCase()}`}
    />
  );
}

interface BarsProps {
  axis: Axis;
  values: readonly number[];
  range: readonly [number, number];
  onCell: (cell: Cell) => void;
}

function Bars({ axis, values, range: [low, high], onCell }: BarsProps) {
  const rows = values.map((value, band) => ({ value, band })).reverse();
  return (
    <div
      className={styles.bars}
      style={{ gridTemplateRows: `repeat(${values.length}, minmax(0, 1fr))` }}
      role="img"
      aria-label={`Latest band energy on axis ${axis.toUpperCase()}`}
    >
      {rows.map(({ value, band }) => (
        <span
          key={band}
          className={styles.barRow}
          onPointerEnter={() => onCell({ axis, band, value })}
        >
          <div style={{ width: `${Math.max(0, Math.min(1, (value - low) / (high - low))) * 100}%` }} />
        </span>
      ))}
    </div>
  );
}
