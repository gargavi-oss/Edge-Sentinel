/** Short names for the generated API types. Run `npm run gen:api` after API changes. */
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Meta = Schemas["MetaOut"];
export type Health = Schemas["HealthOut"];
export type Latest = Schemas["LatestOut"];
export type MachineState = Latest["state"];
export type Session = Schemas["SessionOut"];
export type SessionKind = Session["kind"];
export type SessionOverview = Schemas["SessionOverviewOut"];
export type SessionInput = Schemas["SessionIn"];
export type Label = Schemas["LabelOut"];
export type LabelInput = Schemas["LabelIn"];
export type RecordCommands = Schemas["RecordCommandsOut"];
export type Trend = Schemas["TrendOut"];
export type Spectrum = Schemas["SpectrumOut"];
export type SpectrumHistory = Schemas["SpectrumHistoryOut"];
export type IngestStats = Schemas["IngestStatsOut"];
export type Alert = Schemas["AlertOut"];
export type Model = Schemas["ModelOut"];
export type Metrics = Schemas["Metrics"];
export type MetricsResult = Schemas["MetricsOut"];

export type Axis = "x" | "y" | "z";
export const AXES: readonly Axis[] = ["x", "y", "z"];
