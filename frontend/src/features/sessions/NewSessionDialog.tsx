import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { useCreateSession, useMeta } from "../../api/hooks";
import type { SessionInput, SessionKind, SessionOverview } from "../../api/types";
import { RecordCommand } from "../../components/RecordCommand";
import { Button, ErrorNote, Field, ui } from "../../components/ui";
import { sentence } from "../../lib/format";
import styles from "./NewSessionDialog.module.css";

const KINDS: Record<SessionKind, string> = {
  data: "Data, with a known condition",
  commission: "Commissioning, machine is healthy",
  test: "Test, SW0 is up",
};

const NEW_MACHINE = ""; // never a real name: names are required

interface Props {
  sessions: readonly SessionOverview[];
  onClose: () => void;
}

export function NewSessionDialog({ sessions, onClose }: Props) {
  const machines = [...new Set(sessions.map((o) => o.session.rig))];
  // Newest first, so the machine in use right now is already selected.
  const [machine, setMachine] = useState(machines[0] ?? NEW_MACHINE);
  const hasBaseline = sessions.some(
    ({ session, quality }) =>
      session.rig === machine &&
      session.kind === "commission" &&
      session.ended_at !== null &&
      quality.flags.total > 0,
  );
  const dialog = useRef<HTMLDialogElement>(null);
  const [kind, setKind] = useState<SessionKind>("data");
  const meta = useMeta();
  const create = useCreateSession();

  useEffect(() => dialog.current?.showModal(), []);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    create.mutate(readForm(new FormData(event.currentTarget)));
  };

  return (
    <dialog ref={dialog} className={styles.dialog} onClose={onClose} aria-labelledby="new-session">
      {create.data ? (
        <>
          <h2 id="new-session">Session {create.data.id} is ready</h2>
          <div className={styles.record}>
            <RecordCommand sessionId={create.data.id} />
          </div>
          <Button onClick={() => dialog.current?.close()}>Close</Button>
        </>
      ) : (
        <>
          <h2 id="new-session">New session</h2>
          <form className={styles.form} onSubmit={submit}>
            <Field label="Kind">
              <select
                name="kind"
                value={kind}
                onChange={(e) => setKind(e.target.value as SessionKind)}
              >
                {Object.entries(KINDS).map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </Field>
            {machines.length > 0 && (
              <Field label="Machine">
                <select value={machine} onChange={(e) => setMachine(e.target.value)}>
                  {machines.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                  <option value={NEW_MACHINE}>Add a new machine</option>
                </select>
              </Field>
            )}
            {machine === NEW_MACHINE ? (
              <Field label="Machine name" hint="a new mounting counts as a new machine">
                <input name="rig" required maxLength={80} autoComplete="off" />
              </Field>
            ) : (
              <input type="hidden" name="rig" value={machine} />
            )}
            {kind === "data" && (
              <Field label="Condition">
                <select name="label" required defaultValue="">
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
            )}
            <Field label="Speed" hint="rpm">
              <input name="speed_rpm" type="number" min={0} max={60000} />
            </Field>
            {kind === "data" && !hasBaseline && (
              <p className={styles.wide}>
                This machine has no finished commissioning session, so Live cannot judge it yet. To
                set its healthy baseline, choose the kind Commissioning.
              </p>
            )}
            <details>
              <summary>Campaign details</summary>
              <div className={styles.more}>
                <Field label="Mass or shim">
                  <input name="fault_detail" maxLength={200} />
                </Field>
                <Field label="Sensor orientation">
                  <input name="sensor_orientation" maxLength={200} placeholder="Z up" />
                </Field>
                <Field label="Operator">
                  <input name="operator" maxLength={200} />
                </Field>
                <Field label="Bitstream version">
                  <input name="bitstream_version" maxLength={200} />
                </Field>
                <Field label="Host commit">
                  <input name="host_commit" maxLength={200} />
                </Field>
                <Field label="Notes">
                  <textarea name="notes" rows={2} maxLength={2000} />
                </Field>
              </div>
            </details>
            <div className={styles.wide}>
              <ErrorNote error={create.error} />
            </div>
            <div className={`${ui.actions} ${styles.wide}`}>
              <Button primary type="submit" disabled={create.isPending}>
                Create session
              </Button>
              <Button onClick={() => dialog.current?.close()}>Cancel</Button>
            </div>
          </form>
        </>
      )}
    </dialog>
  );
}

function readForm(form: FormData): SessionInput {
  const text = (name: string) => String(form.get(name) ?? "").trim() || null;
  const speed = text("speed_rpm");
  return {
    kind: form.get("kind") as SessionKind,
    rig: text("rig") ?? "",
    label: text("label"),
    speed_rpm: speed === null ? null : Number(speed),
    fault_detail: text("fault_detail"),
    sensor_orientation: text("sensor_orientation"),
    operator: text("operator"),
    bitstream_version: text("bitstream_version"),
    host_commit: text("host_commit"),
    notes: text("notes"),
  };
}
