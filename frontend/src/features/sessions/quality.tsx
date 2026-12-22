import type { Health, SessionOverview } from "../../api/types";
import { Tag } from "../../components/ui";

export function QualityTag({ overview }: { overview: SessionOverview }) {
  const { quality } = overview;
  if (quality.flags.total === 0) return <Tag tone="neutral">No data</Tag>;
  if (quality.must_repeat) return <Tag tone="bad">Repeat</Tag>;
  if (quality.flags.excluded > 0 && overview.session.kind !== "test") {
    return <Tag tone="caution">Some flagged</Tag>;
  }
  return <Tag tone="good">Good</Tag>;
}

interface RecordingTagProps {
  overview: SessionOverview;
  health: Health | undefined;
}

/** Tells a session that is receiving data from one that was only left open. */
export function RecordingTag({ overview: { session, quality }, health }: RecordingTagProps) {
  if (session.ended_at !== null) return <Tag tone="neutral">Stopped</Tag>;
  if (health?.link.state === "connected" && health.session?.id === session.id) {
    return <Tag tone="good">Recording now</Tag>;
  }
  return (
    <Tag tone="caution">
      {quality.flags.total === 0 ? "Waiting for data" : "Open, no data arriving"}
    </Tag>
  );
}
