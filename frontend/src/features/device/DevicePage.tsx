import { useMemo } from "react";
import type { ReactNode } from "react";

import { useHealth, useIngestHistory, useMeta } from "../../api/hooks";
import type { Health, IngestStats } from "../../api/types";
import { TrendChart } from "../../components/TrendChart";
import { ErrorNote, Facts, Loading, Message, Page, Panel, Tag, ui } from "../../components/ui";
import { clock, count, dateTime, fixed } from "../../lib/format";

const LINK_TAGS = {
  connected: <Tag tone="good">Connected</Tag>,
  lost: <Tag tone="bad">Link lost</Tag>,
  no_data: <Tag tone="neutral">Nothing recorded yet</Tag>,
} satisfies Record<Health["link"]["state"], ReactNode>;

export function DevicePage() {
  const health = useHealth(false);
  const history = useIngestHistory();
  const meta = useMeta();
  if (!health.data) {
    return health.error ? <ErrorNote error={health.error} /> : <Loading what="the device" />;
  }
  const { link, counters, counters_at, flags, device_uptime_ms, session } = health.data;

  return (
    <Page title="Device" intro="The FPGA, the USB link and the ingest process.">
      <Panel title="Link" note={LINK_TAGS[link.state]}>
        <Facts
          items={[
            [
              "Packet rate, last 10 s",
              `${fixed(link.packet_rate_hz, 1)} of ${fixed(link.expected_rate_hz, 1, "/s")}`,
            ],
            ["Since last packet", fixed(link.seconds_since_last_packet, 1, "s")],
            ["FPGA running for", device_uptime_ms === null ? "–" : clock(device_uptime_ms / 1000)],
            ["Recording into", session ? `Session ${session.id}` : "–"],
            ["Interface contract", meta.data ? `ICD v${meta.data.icd_version}` : "–"],
            [
              "Live inference",
              health.data.inference_error
                ? "Failing, see the Model page"
                : health.data.inference_running
                  ? "Running"
                  : "Stopped",
            ],
          ]}
        />
      </Panel>
      <Panel title="Ingest counters" note={counters_at && `Written ${dateTime(counters_at)}`}>
        {counters ? (
          <Facts
            items={[
              ["Packets", count(counters.packets)],
              ["Stored", count(counters.stored)],
              ["CRC errors", count(counters.crc_errors)],
              ["Lost packets", count(counters.lost_seq)],
              ["Resyncs", count(counters.resyncs)],
              ["Port reopened", count(counters.reconnects)],
              ["Device resets", count(counters.device_resets)],
              ["Refused test packets", count(counters.rejected_test)],
            ]}
          />
        ) : (
          <Message title="Ingest has not run yet">Counters are written every 10 seconds.</Message>
        )}
      </Panel>
      <Panel title="Window flags" note="In the current session">
        <Facts
          items={[
            ["Windows", count(flags.total)],
            ["Saturated (SAT)", count(flags.sat)],
            ["Missed samples (OVR)", count(flags.ovr)],
            ["Temperature failed (TEMP_ERR)", count(flags.temp_err)],
            ["Test vector (TEST)", count(flags.test)],
          ]}
        />
      </Panel>
      <ErrorNote error={history.error} />
      {history.data && history.data.length > 1 && <RunHistory rows={history.data} />}
    </Page>
  );
}

interface Interval {
  at: string;
  timeMs: number;
  rate: number | null;
  crc: number;
  lost: number;
}

/** Counters are cumulative; the soak tests need what happened between two rows. */
function toIntervals(rows: IngestStats[]): Interval[] {
  const run = rows.filter((row) => row.run_id === rows.at(-1)?.run_id);
  const start = Date.parse(run[0]?.at ?? "");
  return run.slice(1).map((row, i) => {
    const previous = run[i] as IngestStats;
    const seconds = (Date.parse(row.at) - Date.parse(previous.at)) / 1000;
    return {
      at: row.at,
      timeMs: Date.parse(row.at) - start,
      rate: seconds > 0 ? (row.counters.packets - previous.counters.packets) / seconds : null,
      crc: row.counters.crc_errors - previous.counters.crc_errors,
      lost: row.counters.lost_seq - previous.counters.lost_seq,
    };
  });
}

function RunHistory({ rows }: { rows: IngestStats[] }) {
  const intervals = useMemo(() => toIntervals(rows), [rows]);
  const timesMs = useMemo(() => intervals.map((i) => i.timeMs), [intervals]);
  const series = useMemo(
    () => [{ name: "Packets/s", color: "--petrol", values: intervals.map((i) => i.rate) }],
    [intervals],
  );
  const troubled = intervals.filter((i) => i.crc > 0 || i.lost > 0).reverse();
  if (intervals.length < 2) return null;

  return (
    <Panel title="This ingest run" note="One point every 10 seconds, last hour">
      <TrendChart
        timesMs={timesMs}
        series={series}
        unit="/s"
        digits={2}
        height={160}
        fromZero
        description="Packets per second over the current ingest run"
      />
      {troubled.length === 0 ? (
        <p>No CRC errors and no lost packets in this period.</p>
      ) : (
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr>
                <th>10 seconds ending</th>
                <th className={ui.number}>CRC errors</th>
                <th className={ui.number}>Lost packets</th>
              </tr>
            </thead>
            <tbody>
              {troubled.slice(0, 20).map(({ at, crc, lost }) => (
                <tr key={at}>
                  <td>{dateTime(at)}</td>
                  <td className={ui.number}>{count(crc)}</td>
                  <td className={ui.number}>{count(lost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}
