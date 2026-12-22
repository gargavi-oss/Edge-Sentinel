import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type {
  Alert,
  Health,
  IngestStats,
  Label,
  LabelInput,
  Latest,
  Meta,
  MetricsResult,
  Model,
  RecordCommands,
  Session,
  SessionInput,
  SessionOverview,
  Spectrum,
  SpectrumHistory,
  Trend,
} from "./types";

/** Handbook 9.1: 500 ms on Live, 5 s elsewhere. Heavier series refresh less often. */
const LIVE_MS = 500;
const SERIES_MS = 1000;
const IDLE_MS = 5000;
/** Faster than the other pages' data, because the header must show a new alarm. */
const HEALTH_MS = 2000;

export function useMeta() {
  return useQuery({
    queryKey: ["meta"],
    queryFn: ({ signal }) => api.get<Meta>("/meta", {}, signal),
    staleTime: Infinity,
  });
}

export function useHealth(live: boolean) {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.get<Health>("/health", {}, signal),
    refetchInterval: live ? LIVE_MS : HEALTH_MS,
  });
}

export function useLatest() {
  return useQuery({
    queryKey: ["latest"],
    queryFn: ({ signal }) => api.get<Latest>("/latest", {}, signal),
    refetchInterval: LIVE_MS,
  });
}

export function useLatestSpectrum(enabled: boolean) {
  return useQuery({
    queryKey: ["spectrum", "latest"],
    queryFn: ({ signal }) => api.get<Spectrum>("/spectrum/latest", {}, signal),
    refetchInterval: LIVE_MS,
    enabled,
  });
}

interface SeriesOptions {
  /** Omit for the live session. */
  sessionId?: number;
  /** Newest part only. Omit for the whole session. */
  seconds?: number;
  live?: boolean;
  enabled?: boolean;
}

export function useTrend({ sessionId, seconds, live = false, enabled = true }: SeriesOptions) {
  return useQuery({
    queryKey: ["trend", sessionId, seconds],
    queryFn: ({ signal }) =>
      api.get<Trend>("/windows", { session_id: sessionId, seconds, points: 600 }, signal),
    refetchInterval: live ? SERIES_MS : false,
    placeholderData: live ? keepPreviousData : undefined,
    enabled,
  });
}

export function useSpectrumHistory({
  sessionId,
  seconds,
  live = false,
  enabled = true,
}: SeriesOptions) {
  return useQuery({
    queryKey: ["spectrum", "history", sessionId, seconds],
    queryFn: ({ signal }) =>
      api.get<SpectrumHistory>(
        "/spectrum/history",
        { session_id: sessionId, seconds, columns: 240 },
        signal,
      ),
    refetchInterval: live ? SERIES_MS : false,
    placeholderData: live ? keepPreviousData : undefined,
    enabled,
  });
}

export function useSessions() {
  return useQuery({
    queryKey: ["sessions"],
    queryFn: ({ signal }) => api.get<SessionOverview[]>("/sessions", {}, signal),
    refetchInterval: IDLE_MS,
  });
}

export function useSession(id: number) {
  return useQuery({
    queryKey: ["session", id],
    queryFn: ({ signal }) => api.get<SessionOverview>(`/session/${id}`, {}, signal),
    refetchInterval: ({ state }) => (state.data?.session.ended_at === null ? IDLE_MS : false),
  });
}

export function useRecordCommands(sessionId: number) {
  return useQuery({
    queryKey: ["record-commands", sessionId],
    queryFn: ({ signal }) =>
      api.get<RecordCommands>(`/session/${sessionId}/record-commands`, {}, signal),
    refetchInterval: IDLE_MS, // the board may be plugged in while this is on screen
  });
}

export function useLabels(sessionId: number | undefined) {
  return useQuery({
    queryKey: ["labels", sessionId],
    queryFn: ({ signal }) => api.get<Label[]>(`/session/${sessionId}/labels`, {}, signal),
    enabled: sessionId !== undefined,
  });
}

export function useIngestHistory() {
  return useQuery({
    queryKey: ["ingest-history"],
    queryFn: ({ signal }) => api.get<IngestStats[]>("/ingest/history", { limit: 360 }, signal),
    refetchInterval: IDLE_MS,
  });
}

export function useAlerts() {
  return useQuery({
    queryKey: ["alerts"],
    queryFn: ({ signal }) => api.get<Alert[]>("/alerts", {}, signal),
    refetchInterval: IDLE_MS,
  });
}

export function useModel() {
  return useQuery({
    queryKey: ["model"],
    queryFn: ({ signal }) => api.get<Model>("/model", {}, signal),
  });
}

export function useMetrics() {
  return useQuery({
    queryKey: ["metrics"],
    queryFn: ({ signal }) => api.get<MetricsResult>("/model/metrics", {}, signal),
  });
}

/** A mutation that refreshes the named queries once it has succeeded. */
function useAction<Input, Output>(
  action: (input: Input) => Promise<Output>,
  ...invalidates: string[]
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSettled: () =>
      Promise.all(invalidates.map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
}

export const useCreateSession = () =>
  useAction((input: SessionInput) => api.post<Session>("/session", input), "sessions");

export const useStopSession = () =>
  useAction((id: number) => api.post<Session>(`/session/${id}/stop`), "sessions", "session");

export const useCreateLabel = () =>
  useAction((input: LabelInput) => api.post<Label>("/label", input), "labels");

export const useDeleteLabel = () => useAction((id: number) => api.delete(`/label/${id}`), "labels");

export const useAcknowledgeAlert = () =>
  useAction((id: number) => api.post<Alert>(`/alerts/${id}/acknowledge`), "alerts");

export const useReloadModel = () =>
  useAction(() => api.post<Model>("/model/reload"), "model", "metrics");
