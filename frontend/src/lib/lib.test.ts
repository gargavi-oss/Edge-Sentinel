import { describe, expect, it } from "vitest";

import { apiUrl } from "../api/client";
import { clock, fixed, hertz, percent, sentence } from "./format";
import { energyRange, rampColor } from "./ramp";

describe("format", () => {
  it("formats durations", () => {
    expect(clock(75)).toBe("1:15");
    expect(clock(3725)).toBe("1:02:05");
    expect(clock(59.7)).toBe("1:00");
  });
  it("shows missing values as a dash, never as zero", () => {
    expect(fixed(null, 2, "°C")).toBe("–");
    expect(fixed(0, 2, "g")).toBe("0.00\u00a0g");
  });
  it("formats frequency, ratios and names", () => {
    expect(hertz(208.3)).toBe("208 Hz");
    expect(hertz(2500)).toBe("2.50 kHz");
    expect(percent(0.0005, 2)).toBe("0.05\u00a0%");
    expect(sentence("not_commissioned")).toBe("Not commissioned");
  });
});

describe("ramp", () => {
  it("gets darker from start to end and clamps outside", () => {
    const lightness = [0, 0.25, 0.5, 0.75, 1].map((t) =>
      rampColor(t).reduce((sum, channel) => sum + channel, 0),
    );
    expect(lightness).toEqual([...lightness].sort((a, b) => b - a));
    expect(rampColor(-1)).toEqual(rampColor(0));
    expect(rampColor(9)).toEqual(rampColor(1));
  });
  it("uses steady whole-number limits", () => {
    expect(energyRange([[3.2, 11.1]])).toEqual([2, 12]);
    expect(energyRange([])).toEqual([0, 16]);
  });
});

describe("apiUrl", () => {
  it("leaves out undefined parameters", () => {
    expect(apiUrl("/windows", { session_id: undefined, points: 600 })).toBe(
      "/api/windows?points=600",
    );
  });
});
