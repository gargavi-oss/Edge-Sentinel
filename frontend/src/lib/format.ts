const EMPTY = "–";
const integer = new Intl.NumberFormat("en");

export const count = (value: number | null | undefined): string =>
  value == null ? EMPTY : integer.format(value);

export const fixed = (value: number | null | undefined, digits: number, unit = ""): string =>
  value == null ? EMPTY : `${value.toFixed(digits)}${unit && `\u00a0${unit}`}`;

/** Small ratios need decimals: 0.05 % must not read as 0 %. */
export const percent = (ratio: number | null | undefined, digits = 0): string =>
  ratio == null ? EMPTY : `${(ratio * 100).toFixed(digits)}\u00a0%`;

/** 75 s → "1:15", 3 725 s → "1:02:05". */
export function clock(totalSeconds: number): string {
  const whole = Math.max(0, Math.round(totalSeconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const seconds = String(whole % 60).padStart(2, "0");
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, "0")}:${seconds}`
    : `${minutes}:${seconds}`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY;
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function hertz(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(2)} kHz` : `${Math.round(value)} Hz`;
}

export const sentence = (text: string): string =>
  text.charAt(0).toUpperCase() + text.slice(1).replaceAll("_", " ");
