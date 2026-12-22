import { Link, NavLink, Outlet, useLocation } from "react-router";

import { ApiError } from "../api/client";
import { useHealth } from "../api/hooks";
import type { Health } from "../api/types";
import { clock } from "../lib/format";
import { STATE_WORDS } from "../lib/machineState";
import { useStale } from "../lib/useStale";
import styles from "./Shell.module.css";

const PAGES = [
  ["/", "Live"],
  ["/history", "History"],
  ["/label", "Label"],
  ["/alerts", "Alerts"],
  ["/model", "Model"],
  ["/device", "Device"],
] as const;

export function Shell() {
  const onLivePage = useLocation().pathname === "/";
  const { data: health, error, dataUpdatedAt } = useHealth(onLivePage);
  const stale = useStale(dataUpdatedAt, onLivePage ? 3000 : 6000);
  const offline = stale !== null || (error instanceof ApiError && error.isUnreachable);

  return (
    <>
      <header className={styles.top}>
        <NavLink to="/" className={styles.brand}>
          EdgeSentinel
        </NavLink>
        <nav className={styles.nav} aria-label="Main">
          {PAGES.map(([path, name]) => (
            <NavLink key={path} to={path} end={path === "/"}>
              {name}
            </NavLink>
          ))}
        </nav>
        {health && !offline && health.link.state !== "no_data" && (
          <span className={styles.link}>
            <strong>{STATE_WORDS[health.machine_state]}</strong>,{" "}
            {health.link.packet_rate_hz.toFixed(1)} of {health.link.expected_rate_hz.toFixed(1)}{" "}
            packets/s
          </span>
        )}
      </header>
      {offline ? (
        <div role="alert" className={styles.banner}>
          <strong>The API is not answering.</strong> Nothing on this page is up to date. Start or
          restart it with <code>python -m host.api</code> in the backend folder.
        </div>
      ) : (
        health && <StatusBanner health={health} onLivePage={onLivePage} />
      )}
      <main className={styles.main}>
        <Outlet />
      </main>
    </>
  );
}

function StatusBanner({ health, onLivePage }: { health: Health; onLivePage: boolean }) {
  const { link, session, machine_state: state } = health;
  if (link.state === "lost") {
    return (
      <div role="alert" className={styles.banner}>
        <strong>Link lost.</strong> The last packet arrived{" "}
        {clock(link.seconds_since_last_packet ?? 0)} ago. Check the USB cable, that LD0 blinks, and
        that ingest is running.
      </div>
    );
  }
  if (link.state === "connected" && session?.kind === "test") {
    return (
      <div className={`${styles.banner} ${styles.quiet}`}>
        <strong>Test mode.</strong> These windows come from the FPGA’s test vector, not the sensor.
      </div>
    );
  }
  if (!onLivePage && (state === "alarm" || state === "watch")) {
    return (
      <div role="alert" className={`${styles.banner} ${state === "watch" ? styles.watch : ""}`}>
        <strong>
          {STATE_WORDS[state]} on {session?.rig}.
        </strong>{" "}
        {state === "alarm"
          ? "The vibration has stayed away from its healthy baseline."
          : "The vibration has moved away from its healthy baseline."}{" "}
        <Link to="/">Show live data</Link>
      </div>
    );
  }
  if (!onLivePage && state === "model_error") {
    return (
      <div role="alert" className={`${styles.banner} ${styles.quiet}`}>
        <strong>No verdict.</strong> The model keeps failing, so faults will not be noticed.{" "}
        <Link to="/model">Show the error</Link>
      </div>
    );
  }
  return null;
}
