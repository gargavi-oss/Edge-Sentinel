import { useHealth, useMetrics, useModel, useReloadModel } from "../../api/hooks";
import type { Metrics } from "../../api/types";
import {
  Button,
  ErrorNote,
  Facts,
  Loading,
  Message,
  Page,
  Panel,
  Tag,
  ui,
} from "../../components/ui";
import { count, fixed, percent, sentence } from "../../lib/format";
import { rampCss } from "../../lib/ramp";

export function ModelPage() {
  const model = useModel();
  const metrics = useMetrics();
  const reload = useReloadModel();
  const { data: health } = useHealth(false);

  return (
    <Page
      title="Model"
      intro="What decides between Normal, Watch and Alarm, and how well it did in its last evaluation."
      actions={
        <Button disabled={reload.isPending} onClick={() => reload.mutate(undefined)}>
          Reload model
        </Button>
      }
    >
      <ErrorNote error={model.error ?? reload.error} />
      {health?.inference_error && (
        <ErrorNote
          error={
            new Error(
              `The model keeps failing on live data, so there is no verdict. ${health.inference_error}`,
            )
          }
        />
      )}
      {model.isPending && <Loading what="the model" height={120} />}
      {model.data && (
        <Panel
          title={model.data.version}
          note={
            model.data.provisional ? (
              <Tag tone="caution">Provisional, not the trained model</Tag>
            ) : (
              <Tag tone="good">Trained model in use</Tag>
            )
          }
        >
          <p>{model.data.description}</p>
          {model.data.classes.length > 0 && (
            <p>Conditions it can name: {model.data.classes.map(sentence).join(", ")}.</p>
          )}
          {model.data.load_error && !reload.error && (
            <ErrorNote error={new Error(model.data.load_error)} />
          )}
        </Panel>
      )}
      <ErrorNote error={metrics.error} />
      {metrics.data?.available === false && (
        <Message title="No evaluation yet">
          Accuracy, F1 and the confusion matrix appear here once the evaluation writes metrics.json
          into the backend’s artifacts folder.
        </Message>
      )}
      {metrics.data?.metrics && <Evaluation metrics={metrics.data.metrics} />}
    </Page>
  );
}

function Evaluation({ metrics }: { metrics: Metrics }) {
  const classes = metrics.classes ?? [];
  const matrix = metrics.confusion_matrix ?? [];
  const recall = metrics.per_class_recall ?? {};
  return (
    <>
      <Panel title="Evaluation" note={metrics.split && `Split: ${metrics.split}`}>
        <Facts
          items={[
            ["Macro F1", fixed(metrics.macro_f1, 2)],
            ["Accuracy", percent(metrics.accuracy)],
            ["False-alarm rate", percent(metrics.false_alarm_rate, 1)],
            ["Evaluated model", metrics.model_version ?? "–"],
          ]}
        />
      </Panel>
      {matrix.length > 0 && (
        <Panel title="Confusion matrix" note="Windows. Darker is a larger share of the row">
          <div className={ui.tableWrap}>
            <table className={ui.table}>
              <thead>
                <tr>
                  <th>True condition</th>
                  {classes.map((name) => (
                    <th key={name} className={ui.number}>
                      Predicted {name}
                    </th>
                  ))}
                  <th className={ui.number}>Recall</th>
                </tr>
              </thead>
              <tbody>
                {matrix.map((row, i) => {
                  const name = classes[i] ?? `Class ${i}`;
                  const total = row.reduce((sum, n) => sum + n, 0);
                  return (
                    <tr key={name}>
                      <th scope="row">{sentence(name)}</th>
                      {row.map((n, j) => {
                        const share = total > 0 ? n / total : 0;
                        return (
                          <td
                            key={classes[j] ?? j}
                            className={ui.number}
                            style={{
                              paddingInline: 16,
                              background: rampCss(share * 0.8),
                              color: share > 0.6 ? "#fff" : "var(--ink)",
                            }}
                          >
                            {count(n)}
                          </td>
                        );
                      })}
                      <td className={ui.number}>
                        {percent(recall[name] ?? (total > 0 ? (row[i] ?? 0) / total : null))}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}
