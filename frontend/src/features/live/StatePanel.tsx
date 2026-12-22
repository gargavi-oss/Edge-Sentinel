import { Link } from "react-router";

import type { Latest } from "../../api/types";
import { clock, fixed, sentence } from "../../lib/format";
import { STATE_WORDS } from "../../lib/machineState";
import styles from "./StatePanel.module.css";

interface Props {
  latest: Latest;
  /** Set when updates stopped. An old verdict must never look current. */
  staleSeconds: number | null;
}

/** The one thing to read from across the room. */
export function StatePanel({ latest, staleSeconds }: Props) {
  const stale = staleSeconds !== null;
  const { state, session } = latest;
  const window = stale ? null : latest.window;
  const inference = stale ? null : latest.inference;
  const axes = window?.axes;
  const strongest = axes && Math.max(axes.x.rms_g, axes.y.rms_g, axes.z.rms_g);
  return (
    <section
      className={styles.panel}
      data-state={stale ? "unknown" : state}
      aria-label="Machine state"
    >
      <div>
        <h1 className={styles.word} aria-live="polite">
          {stale ? "Unknown" : STATE_WORDS[state]}
        </h1>
        <p className={styles.detail}>
          {stale
            ? `No update for ${clock(staleSeconds)}. The last known state was ${STATE_WORDS[state]}, but the machine may have changed since.`
            : explain(latest)}{" "}
          {!stale && state === "model_error" && <Link to="/model">Show the error</Link>}
        </p>
      </div>
      <dl className={styles.readings}>
        <div>
          <dt>Machine</dt>
          <dd>{session?.rig ?? "–"}</dd>
        </div>
        <div>
          <dt>Speed</dt>
          <dd>{fixed(session?.speed_rpm, 0, "rpm")}</dd>
        </div>
        <div>
          <dt>Highest RMS</dt>
          <dd>{fixed(strongest, 3, "g")}</dd>
        </div>
        <div>
          <dt>Board</dt>
          <dd>
            {stale ? "–" : window?.temp_c == null ? "Unavailable" : fixed(window.temp_c, 1, "°C")}
          </dd>
        </div>
        <div>
          <dt>Recording into</dt>
          <dd>{session ? <Link to={`/history/${session.id}`}>Session {session.id}</Link> : "–"}</dd>
        </div>
        <div>
          <dt>Score / threshold</dt>
          <dd>
            {inference?.score == null
              ? "–"
              : `${inference.score.toFixed(2)} / ${fixed(inference.threshold, 2)}`}
          </dd>
        </div>
      </dl>
    </section>
  );
}

function explain({ state, session, inference }: Latest): string {
  const cause =
    inference?.label && inference.label !== "healthy"
      ? ` Most likely ${inference.label}, ${Math.round((inference.confidence ?? 0) * 100)} % sure.`
      : "";
  switch (state) {
    case "normal":
      return skipped(inference) ?? "The vibration matches this machine’s healthy baseline.";
    case "watch":
      return `The vibration has moved away from the healthy baseline.${cause}`;
    case "alarm":
      return `The vibration has stayed away from the healthy baseline. Inspect the machine.${cause}`;
    case "commissioning":
      return `Recording the healthy baseline of ${session?.rig ?? "this machine"}. Record at least 2 minutes at this speed, then stop the session.`;
    case "model_error":
      return "Packets are arriving, but the model keeps failing, so a fault would not be noticed.";
    case "not_commissioned":
      return `${session?.rig ?? "This machine"} has no healthy baseline yet. Record a commissioning session, then stop it.`;
    case "link_lost":
      return "No valid packet for more than 2 seconds. The charts show the last data received.";
    case "test_mode":
      return "Test-vector windows are stored but never judged.";
    case "starting":
      return "Packets are arriving. The first verdict takes about a second.";
  }
}

function skipped(inference: Latest["inference"]): string | null {
  if (!inference || inference.windows_used > 0) return null;
  const reasons = Object.keys(inference.windows_skipped).map(sentence).join(" and ");
  return `The state is on hold: every window in the last second was flagged ${reasons}.`;
}
