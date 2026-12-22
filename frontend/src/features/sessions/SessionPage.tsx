import { useMemo } from "react";
import { Link, useParams } from "react-router";

import { apiUrl } from "../../api/client";
import {
  useHealth,
  useLabels,
  useMeta,
  useSession,
  useSpectrumHistory,
  useStopSession,
  useTrend,
} from "../../api/hooks";
import type { Label, SessionOverview } from "../../api/types";
import { RmsChart, TemperatureChart } from "../../components/SessionCharts";
import { RecordCommand } from "../../components/RecordCommand";
import type { TimeSpan } from "../../components/TrendChart";
import { Waterfall } from "../../components/Waterfall";
import {
  ConfirmButton,
  ErrorNote,
  Facts,
  Loading,
  Message,
  Page,
  Panel,
  ui,
} from "../../components/ui";
import { clock, count, dateTime, fixed, percent, sentence } from "../../lib/format";
import { QualityTag, RecordingTag } from "./quality";

export const toSpans = (labels: readonly Label[] | undefined): TimeSpan[] =>
  (labels ?? []).map((l) => ({
    startMs: l.t_start_ms,
    endMs: l.t_end_ms,
    text: sentence(l.label),
  }));

export function SessionPage() {
  const id = Number(useParams().id);
  const overview = useSession(id);
  if (overview.data) return <SessionDetail key={id} overview={overview.data} />;
  return (
    <Page title={`Session ${id}`} intro={<Link to="/history">Back to all sessions</Link>}>
      {overview.isPending ? (
        <Loading what="the session" height={400} />
      ) : (
        <ErrorNote error={overview.error} />
      )}
    </Page>
  );
}

function SessionDetail({ overview }: { overview: SessionOverview }) {
  const { session, quality, duration_s } = overview;
  const hasData = quality.flags.total > 0;
  const options = { sessionId: session.id, enabled: hasData };
  const meta = useMeta();
  const trend = useTrend(options);
  const history = useSpectrumHistory(options);
  const labels = useLabels(session.id);
  const spans = useMemo(() => toSpans(labels.data), [labels.data]);
  const stop = useStopSession();
  const { data: health } = useHealth(false);

  return (
    <Page
      title={`Session ${session.id}`}
      intro={<Link to="/history">Back to all sessions</Link>}
      actions={
        <>
          {session.ended_at === null && (
            <ConfirmButton
              action="Stop session"
              question="A stopped session cannot be reopened."
              cancel="Keep it open"
              disabled={stop.isPending}
              onConfirm={() => stop.mutate(session.id)}
            />
          )}
          {hasData && (
            <>
              <Link className={ui.button} to={`/label?session=${session.id}`}>
                Label
              </Link>
              <a className={ui.button} href={apiUrl(`/session/${session.id}/export.csv`)} download>
                Download CSV
              </a>
            </>
          )}
        </>
      }
    >
      <ErrorNote error={stop.error} />
      <Panel title="Recording" note={<RecordingTag overview={overview} health={health} />}>
        <Facts
          items={[
            ["Kind", sentence(session.kind)],
            ["Condition", session.label ? sentence(session.label) : "–"],
            ["Machine", session.rig],
            ["Speed", fixed(session.speed_rpm, 0, "rpm")],
            ["Length", clock(duration_s)],
            ["Started", dateTime(session.created_at)],
            ["Stopped", session.ended_at ? dateTime(session.ended_at) : "Still open"],
            ["Mass or shim", session.fault_detail ?? "–"],
            ["Sensor orientation", session.sensor_orientation ?? "–"],
            ["Operator", session.operator ?? "–"],
            ["Bitstream", session.bitstream_version ?? "–"],
            ["Host commit", session.host_commit ?? "–"],
          ]}
        />
        {session.notes && <p style={{ marginTop: 16 }}>{session.notes}</p>}
      </Panel>
      <Panel title="Data quality" note={<QualityTag overview={overview} />}>
        <Facts
          items={[
            ["Windows stored", count(quality.flags.total)],
            [
              "Lost packets",
              `${count(quality.counters.lost_seq)} (${percent(quality.lost_ratio, 2)})`,
            ],
            ["Missed samples", `${count(quality.flags.ovr)} (${percent(quality.ovr_ratio, 2)})`],
            ["Saturated windows", count(quality.flags.sat)],
            ["Left out of training", count(quality.flags.excluded)],
            ["CRC errors", count(quality.counters.crc_errors)],
            ["Resyncs", count(quality.counters.resyncs)],
            ["Device resets", count(quality.counters.device_resets)],
          ]}
        />
      </Panel>
      {!hasData &&
        (session.ended_at === null ? (
          <Panel title="Start recording">
            <RecordCommand sessionId={session.id} />
          </Panel>
        ) : (
          <Message title="Nothing was recorded in this session">
            It was stopped before any packet arrived. Create a new session to record.
          </Message>
        ))}
      {hasData && trend.isPending && <Loading what="the charts" height={300} />}
      <ErrorNote error={trend.error ?? history.error} />
      {trend.data && (
        <>
          <Panel title="Vibration RMS" note={spans.length > 0 && "Shaded parts are labelled"}>
            <RmsChart trend={trend.data} spans={spans} />
          </Panel>
          <Panel title="Board temperature">
            <TemperatureChart trend={trend.data} height={150} />
          </Panel>
        </>
      )}
      {history.data && meta.data && (
        <Panel title="Spectrum" note="31 bands from 0 to 5 kHz">
          <Waterfall history={history.data} bandEdgesHz={meta.data.band_edges_hz} />
        </Panel>
      )}
    </Page>
  );
}
