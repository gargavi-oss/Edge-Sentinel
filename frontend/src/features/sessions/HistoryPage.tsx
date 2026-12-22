import { useState } from "react";
import { Link } from "react-router";

import { apiUrl } from "../../api/client";
import { useHealth, useSessions } from "../../api/hooks";
import { Button, ErrorNote, Field, Loading, Message, Page, Panel, ui } from "../../components/ui";
import { clock, count, dateTime, percent, sentence } from "../../lib/format";
import { NewSessionDialog } from "./NewSessionDialog";
import { QualityTag, RecordingTag } from "./quality";

export function HistoryPage() {
  const sessions = useSessions();
  const { data: health } = useHealth(false);
  const [creating, setCreating] = useState(false);
  const [rig, setRig] = useState("");
  const rigs = [...new Set(sessions.data?.map((o) => o.session.rig))].sort();
  const shown = sessions.data?.filter((o) => rig === "" || o.session.rig === rig);

  return (
    <Page
      title="History"
      intro="Every recording, with its data quality. Repeat a session when it lost more than 0.1 % of its samples or packets."
      actions={
        <Button primary onClick={() => setCreating(true)}>
          New session
        </Button>
      }
    >
      {creating && (
        <NewSessionDialog sessions={sessions.data ?? []} onClose={() => setCreating(false)} />
      )}
      <ErrorNote error={sessions.error} />
      {sessions.isPending && <Loading what="sessions" height={400} />}
      {sessions.data?.length === 0 && (
        <Message title="No sessions yet">
          Create one to get the command that starts recording.
        </Message>
      )}
      {shown && shown.length > 0 && (
        <Panel
          title={`${count(shown.length)} sessions`}
          note={
            rigs.length > 1 && (
              <Field label="Machine">
                <select value={rig} onChange={(e) => setRig(e.target.value)}>
                  <option value="">All machines</option>
                  {rigs.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                </select>
              </Field>
            )
          }
        >
          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th>Session</th>
                  <th>Status</th>
                  <th>Started</th>
                  <th>Kind</th>
                  <th>Condition</th>
                  <th>Machine</th>
                  <th className={ui.number}>Speed, rpm</th>
                  <th className={ui.number}>Length</th>
                  <th className={ui.number}>Lost packets</th>
                  <th>Quality</th>
                  <th>Raw data</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((overview) => {
                  const { session, quality, duration_s } = overview;
                  return (
                    <tr key={session.id}>
                      <td>
                        <Link to={`/history/${session.id}`}>Session {session.id}</Link>
                      </td>
                      <td>
                        <RecordingTag overview={overview} health={health} />
                      </td>
                      <td>{dateTime(session.created_at)}</td>
                      <td>{sentence(session.kind)}</td>
                      <td>{session.label ? sentence(session.label) : "–"}</td>
                      <td>{session.rig}</td>
                      <td className={ui.number}>{count(session.speed_rpm)}</td>
                      <td className={ui.number}>{clock(duration_s)}</td>
                      <td className={ui.number}>{percent(quality.lost_ratio, 2)}</td>
                      <td>
                        <QualityTag overview={overview} />
                      </td>
                      <td>
                        <a href={apiUrl(`/session/${session.id}/export.csv`)} download>
                          CSV<span className="visually-hidden"> for session {session.id}</span>
                        </a>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </Page>
  );
}
