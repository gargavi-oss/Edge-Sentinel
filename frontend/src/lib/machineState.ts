import type { MachineState } from "../api/types";

export const STATE_WORDS: Record<MachineState, string> = {
  normal: "Normal",
  watch: "Watch",
  alarm: "Alarm",
  commissioning: "Commissioning",
  not_commissioned: "Not commissioned",
  model_error: "No verdict",
  link_lost: "Link lost",
  test_mode: "Test mode",
  starting: "Starting",
};
