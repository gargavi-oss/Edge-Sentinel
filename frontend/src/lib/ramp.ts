/** One-hue sequential ramp for band energy: pale is quiet, dark is loud. */

type Rgb = readonly [number, number, number];

const STOPS: readonly Rgb[] = [
  [240, 246, 246],
  [176, 211, 213],
  [92, 157, 165],
  [24, 98, 112],
  [5, 38, 48],
];

export function rampColor(position: number): Rgb {
  const clamped = Math.min(1, Math.max(0, position)) * (STOPS.length - 1);
  const index = Math.min(STOPS.length - 2, Math.floor(clamped));
  const from = STOPS[index] as Rgb;
  const to = STOPS[index + 1] as Rgb;
  const t = clamped - index;
  const mix = (channel: 0 | 1 | 2) =>
    Math.round(from[channel] + (to[channel] - from[channel]) * t);
  return [mix(0), mix(1), mix(2)];
}

export const rampCss = (position: number): string => `rgb(${rampColor(position).join(" ")})`;

export const RAMP_GRADIENT = `linear-gradient(to right, ${STOPS.map(
  (c) => `rgb(${c.join(" ")})`,
).join(", ")})`;

/** Whole-number limits around the data, so the scale does not flicker while live. */
export function energyRange(columns: readonly (readonly number[])[]): [number, number] {
  let low = Infinity;
  let high = -Infinity;
  for (const column of columns) {
    for (const value of column) {
      if (value < low) low = value;
      if (value > high) high = value;
    }
  }
  if (!Number.isFinite(low)) return [0, 16];
  const start = Math.floor(low / 2) * 2;
  return [start, Math.max(start + 4, Math.ceil(high / 2) * 2)];
}
