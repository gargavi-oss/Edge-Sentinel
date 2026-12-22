import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { useSearchParams } from "react-router";

import {
  useCreateLabel,
  useDeleteLabel,
  useLabels,
  useMeta,
  useSessions,
  useTrend,
} from "../../api/hooks";
import type { Label, SessionOverview } from "../../api/types";
import { RmsChart } from "../../components/SessionCharts";
import {
  Button,
  ErrorNote,
  Field,
  Loading,
  Message,
  Notice,
  Page,
  Panel,
  ui,
} from "../../components/ui";
import { clock, dateTime, sentence } from "../../lib/format";
import { toSpans } from "../sessions/SessionPage";
import styles from "./LabelPage.module.css";

export function LabelPage() {
  const [params, setParams] = useSearchParams();
  const sessions = useSessions();
  const recorded = sessions.data?.filter((o) => o.quality.flags.total > 0) ?? [];
  const requested = Number(params.get("session"));
  const selected = recorded.find((o) => o.session.id === requested) ?? recorded[0];

  return (
    <Page
      title="Label"
      intro="Drag across the chart to select a time range, choose the condition, and save it for training."
    >
      <ErrorNote error={sessions.error} />
      {sessions.isPending && <Loading what="sessions" height={400} />}
      {sessions.data && !selected && (
        <Message title="Nothing to label yet">Record a session first.</Message>
      )}
      {selected && (
        <>
          <div className={styles.picker}>
            <Field label="Session">
              <select
                value={selected.session.id}
                onChange={(e) => setParams({ session: e.target.value }, { replace: true })}
              >
                {recorded.map((o) => (
                  <option key={o.session.id} value={o.session.id}>
                    {describe(o)}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Labeller key={selected.session.id} sessionId={selected.session.id} />
        </>
      )}
    </Page>
  );
}

const describe = ({ session, duration_s }: SessionOverview): string =>
  `Session ${session.id}: ${session.rig}, ${session.label ?? session.kind}, ${clock(duration_s)}`;

/** What the form holds. Times are text in seconds, as typed. */
interface Draft {
  start: string;
  end: string;
  label: string;
  author: string;
}

const seconds = (ms: number) => (ms / 1000).toFixed(1);
const toMs = (text: string) => Math.round(Number(text) * 1000);
const summary = (l: Pick<Label, "label" | "t_start_ms" | "t_end_ms">) =>
  `${sentence(l.label)}, ${seconds(l.t_start_ms)} s to ${seconds(l.t_end_ms)} s`;

function Labeller({ sessionId }: { sessionId: number }) {
  const trend = useTrend({ sessionId });
  const labels = useLabels(sessionId);
  const create = useCreateLabel();
  const remove = useDeleteLabel();
  const [draft, setDraft] = useState<Draft>(() => ({
    start: "",
    end: "",
    label: "",
    author: recall(),
  }));
  const [saved, setSaved] = useState<Label | null>(null);
  const [deleted, setDeleted] = useState<Label | null>(null);
  const spans = useMemo(() => toSpans(labels.data), [labels.data]);

  const change = (changes: Partial<Draft>) => {
    if (create.isError) create.reset(); // the message was about the old values
    setDraft((old) => ({ ...old, ...changes }));
  };

  const save = () => {
    const author = draft.author.trim();
    remember(author);
    setDeleted(null);
    setSaved(null);
    create.mutate(
      {
        session: sessionId,
        t_start_ms: toMs(draft.start),
        t_end_ms: toMs(draft.end),
        label: draft.label,
        author: author || null,
      },
      {
        onSuccess: (label) => {
          setSaved(label);
          change({ start: "", end: "", label: "" });
        },
      },
    );
  };

  const deleteLabel = (label: Label) => {
    setSaved(null);
    setDeleted(null);
    remove.mutate(label.id, { onSuccess: () => setDeleted(label) });
  };

  const undoDelete = (label: Label) =>
    create.mutate(
      {
        session: label.session_id,
        t_start_ms: label.t_start_ms,
        t_end_ms: label.t_end_ms,
        label: label.label,
        author: label.author,
      },
      {
        onSuccess: (restored) => {
          setDeleted(null);
          setSaved(restored);
        },
      },
    );

  const overlapping =
    draft.start && draft.end
      ? labels.data?.find((l) => toMs(draft.start) < l.t_end_ms && l.t_start_ms < toMs(draft.end))
      : undefined;

  return (
    <>
      <Panel title="Vibration RMS">
        <ErrorNote error={trend.error} />
        {trend.isPending && <Loading what="the recording" height={310} />}
        {trend.data && (
          <RmsChart
            trend={trend.data}
            height={280}
            spans={spans}
            onSelect={({ startMs, endMs }) => {
              setSaved(null);
              change({ start: seconds(startMs), end: seconds(endMs) });
            }}
          />
        )}
      </Panel>
      <Panel title="New label">
        <LabelForm draft={draft} onChange={change} onSave={save} disabled={create.isPending} />
        <div className={styles.feedback}>
          {overlapping ? (
            <p role="alert" className={ui.error}>
              This range overlaps {summary(overlapping)}. Choose a range outside it, or delete that
              label first.
            </p>
          ) : (
            <ErrorNote error={create.error ?? remove.error} />
          )}
          <Notice>
            {deleted ? (
              <>
                Deleted: {summary(deleted)}.
                <Button disabled={create.isPending} onClick={() => undoDelete(deleted)}>
                  Undo delete
                </Button>
              </>
            ) : (
              saved && `Saved: ${summary(saved)}.`
            )}
          </Notice>
        </div>
      </Panel>
      {labels.data && labels.data.length > 0 && (
        <LabelTable labels={labels.data} onDelete={deleteLabel} disabled={remove.isPending} />
      )}
    </>
  );
}

interface LabelFormProps {
  draft: Draft;
  onChange: (changes: Partial<Draft>) => void;
  onSave: () => void;
  disabled: boolean;
}

function LabelForm({ draft, onChange, onSave, disabled }: LabelFormProps) {
  const meta = useMeta();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSave();
  };

  return (
    <form className={styles.form} onSubmit={submit}>
      <Field label="Start" hint="seconds">
        <input
          name="start"
          type="number"
          step="0.1"
          min={0}
          required
          value={draft.start}
          onChange={(e) => onChange({ start: e.target.value })}
        />
      </Field>
      <Field label="End" hint="seconds">
        <input
          name="end"
          type="number"
          step="0.1"
          min={0}
          required
          value={draft.end}
          onChange={(e) => onChange({ end: e.target.value })}
        />
      </Field>
      <Field label="Condition">
        <select
          name="label"
          required
          value={draft.label}
          onChange={(e) => onChange({ label: e.target.value })}
        >
          <option value="" disabled>
            Choose a condition
          </option>
          {meta.data?.labels.map((label) => (
            <option key={label} value={label}>
              {sentence(label)}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Your name">
        <input
          name="author"
          maxLength={200}
          value={draft.author}
          onChange={(e) => onChange({ author: e.target.value })}
        />
      </Field>
      <Button primary type="submit" disabled={disabled}>
        Save label
      </Button>
    </form>
  );
}

interface LabelTableProps {
  labels: Label[];
  onDelete: (label: Label) => void;
  disabled: boolean;
}

function LabelTable({ labels, onDelete, disabled }: LabelTableProps) {
  return (
    <Panel title="Saved labels">
      <div className={ui.tableWrap}>
        <table className={ui.table}>
          <thead>
            <tr>
              <th>Condition</th>
              <th className={ui.number}>Start, s</th>
              <th className={ui.number}>End, s</th>
              <th>By</th>
              <th>Saved</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {labels.map((label) => (
              <tr key={label.id}>
                <td>{sentence(label.label)}</td>
                <td className={ui.number}>{seconds(label.t_start_ms)}</td>
                <td className={ui.number}>{seconds(label.t_end_ms)}</td>
                <td>{label.author ?? "–"}</td>
                <td>{dateTime(label.created_at)}</td>
                <td>
                  <Button disabled={disabled} onClick={() => onDelete(label)}>
                    Delete label
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

const AUTHOR_KEY = "edgesentinel.author";

function recall(): string {
  try {
    return localStorage.getItem(AUTHOR_KEY) ?? "";
  } catch {
    return ""; // storage can be blocked; the field just starts empty
  }
}

function remember(author: string) {
  try {
    localStorage.setItem(AUTHOR_KEY, author);
  } catch {
    // Only a convenience.
  }
}
