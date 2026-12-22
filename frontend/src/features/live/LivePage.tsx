import {
  useLatest,
  useLatestSpectrum,
  useMeta,
  useSpectrumHistory,
  useTrend,
} from "../../api/hooks";
import { RmsChart, TemperatureChart } from "../../components/SessionCharts";
import { Waterfall } from "../../components/Waterfall";
import { ErrorNote, Loading, Message, Panel, ui } from "../../components/ui";
import { useStale } from "../../lib/useStale";
import styles from "./LivePage.module.css";
import { StatePanel } from "./StatePanel";

const WATERFALL_S = 120;
const TREND_S = 600;
const STALE_MS = 3000;

export function LivePage() {
  const latest = useLatest();
  const hasData = latest.data?.window != null;
  const meta = useMeta();
  const spectrum = useLatestSpectrum(hasData);
  const history = useSpectrumHistory({ seconds: WATERFALL_S, live: true, enabled: hasData });
  const trend = useTrend({ seconds: TREND_S, live: true, enabled: hasData });

  const staleSeconds = useStale(latest.dataUpdatedAt, STALE_MS);

  if (!latest.data) {
    return latest.error ? (
      <ErrorNote error={latest.error} />
    ) : (
      <Loading what="the machine state" height={210} />
    );
  }
  if (!hasData) {
    return (
      <Message title="No packets recorded yet">
        Create a session on the History page, then run the ingest command it shows. To try the
        dashboard without hardware, run <code>python -m host.demo</code> in the backend folder.
      </Message>
    );
  }
  return (
    <div className={ui.page}>
      <StatePanel latest={latest.data} staleSeconds={staleSeconds} />
      <ErrorNote error={history.error ?? trend.error} />
      <div className={styles.charts} data-stale={staleSeconds !== null}>
        <Panel title="Spectrum" note="Last 2 minutes, 31 bands from 0 to 5 kHz">
          {history.data && meta.data ? (
            <Waterfall
              history={history.data}
              bandEdgesHz={meta.data.band_edges_hz}
              {...(spectrum.data && { latest: spectrum.data })}
            />
          ) : (
            <Loading what="the spectrum" height={540} />
          )}
        </Panel>
        <div className={styles.trends}>
          <Panel title="Vibration RMS" note="Last 10 minutes">
            {trend.data ? <RmsChart trend={trend.data} /> : <Loading what="the trend" />}
          </Panel>
          <Panel title="Board temperature" note="Last 10 minutes">
            {trend.data ? <TemperatureChart trend={trend.data} /> : <Loading what="the trend" />}
          </Panel>
        </div>
      </div>
    </div>
  );
}
