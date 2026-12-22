import { useState } from "react";

import { useRecordCommands } from "../api/hooks";
import styles from "./RecordCommand.module.css";
import { Button, ErrorNote, Field, Loading } from "./ui";

/** The command that records into a session, with the port already filled in. */
export function RecordCommand({ sessionId }: { sessionId: number }) {
  const commands = useRecordCommands(sessionId);
  const [chosen, setChosen] = useState<string | null>(null);
  if (!commands.data) {
    return commands.error ? (
      <ErrorNote error={commands.error} />
    ) : (
      <Loading what="the serial ports" height={120} />
    );
  }

  const { detected, template } = commands.data;
  const selected =
    detected.find((p) => p.port === chosen) ?? detected.find((p) => p.likely) ?? detected[0];

  return (
    <div className={styles.block}>
      {selected ? (
        <Field label="Port" hint="if no packets arrive, try the other one">
          <select value={selected.port} onChange={(e) => setChosen(e.target.value)}>
            {detected.map((p) => (
              <option key={p.port} value={p.port}>
                {p.port} ({p.likely ? "probably the FPGA" : p.description})
              </option>
            ))}
          </select>
        </Field>
      ) : (
        <p>
          No USB serial port found. Plug in the board and it appears here, or replace{" "}
          <code>PORT</code> yourself.
        </p>
      )}
      <Command text={selected?.command ?? template} />
      <p>
        Run it in a terminal on the computer the board is plugged into. It ends by itself when you
        stop the session.
      </p>
    </div>
  );
}

function Command({ text }: { text: string }) {
  const [result, setResult] = useState<{ text: string; ok: boolean } | null>(null);
  const current = result?.text === text ? result : null;
  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => setResult({ text, ok: true }),
      () => setResult({ text, ok: false }),
    );
  return (
    <div className={styles.command}>
      <code>{text}</code>
      <Button primary onClick={() => void copy()}>
        Copy command
      </Button>
      <span role="status">
        {current && (current.ok ? "Copied" : "Copying is blocked. Select the text instead.")}
      </span>
    </div>
  );
}
