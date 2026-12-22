import { Link } from "react-router";

import { useAcknowledgeAlert, useAlerts } from "../../api/hooks";
import { Button, ErrorNote, Loading, Message, Page, Panel, Tag, ui } from "../../components/ui";
import { dateTime, sentence } from "../../lib/format";

export function AlertsPage() {
  const alerts = useAlerts();
  const acknowledge = useAcknowledgeAlert();
  const waiting = alerts.data?.filter((a) => a.acknowledged_at === null).length ?? 0;

  return (
    <Page
      title="Alerts"
      intro="Each row is one departure from normal. It closes by itself when the machine returns to normal; acknowledge it to show that someone has looked."
    >
      <ErrorNote error={alerts.error ?? acknowledge.error} />
      {alerts.isPending && <Loading what="alerts" />}
      {alerts.data?.length === 0 && (
        <Message title="No alerts">
          An alert appears here when a commissioned machine goes to Watch or Alarm.
        </Message>
      )}
      {alerts.data && alerts.data.length > 0 && (
        <Panel title={waiting > 0 ? `${waiting} to acknowledge` : "All acknowledged"}>
          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Opened</th>
                  <th>Closed</th>
                  <th>Machine</th>
                  <th>Likely cause</th>
                  <th className={ui.number}>Highest score</th>
                  <th className={ui.number}>Threshold</th>
                  <th>Session</th>
                  <th>Acknowledged</th>
                </tr>
              </thead>
              <tbody>
                {alerts.data.map((alert) => (
                  <tr key={alert.id}>
                    <td>
                      <Tag tone={alert.severity === "alarm" ? "bad" : "caution"}>
                        {sentence(alert.severity)}
                      </Tag>
                    </td>
                    <td>{dateTime(alert.opened_at)}</td>
                    <td>{alert.closed_at ? dateTime(alert.closed_at) : "Still open"}</td>
                    <td>{alert.rig}</td>
                    <td>{alert.label ? sentence(alert.label) : "Not identified"}</td>
                    <td className={ui.number}>{alert.peak_score.toFixed(2)}</td>
                    <td className={ui.number}>{alert.threshold.toFixed(2)}</td>
                    <td>
                      <Link to={`/history/${alert.session_id}`}>Session {alert.session_id}</Link>
                    </td>
                    <td>
                      {alert.acknowledged_at ? (
                        dateTime(alert.acknowledged_at)
                      ) : (
                        <Button
                          disabled={acknowledge.isPending}
                          onClick={() => acknowledge.mutate(alert.id)}
                        >
                          Acknowledge
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </Page>
  );
}
