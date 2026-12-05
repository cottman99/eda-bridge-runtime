export type EdaKind = "ads" | "ansysem";

export type RollbackMode = "transaction" | "inverse" | "revert_unsaved" | "none";

export interface SelectedObject {
  id?: string;
  type: string;
  name?: string;
  layer?: string;
  net?: string;
  bbox_uu?: [number, number, number, number];
}

export interface StagedGroup {
  group_id: string;
  label: string;
  eda: EdaKind;
  connection_id?: string | null;
  workspace: string;
  cellview: string;
  cellview_fingerprint?: string;
  selection: SelectedObject[];
  bbox_uu?: [number, number, number, number] | null;
  note: string;
  created_at: string;
  updated_at?: string;
}

export interface StagedBatch {
  batch_id: string;
  state: "collecting" | "dispatched" | "consumed";
  global_note: string;
  groups: StagedGroup[];
  created_at: string;
  updated_at: string;
  dispatched_at?: string | null;
}

export interface VNextJob {
  job_id: string;
  connection_id: string;
  eda: EdaKind;
  mode: "live_patch" | "copy_solve";
  state: string;
  summary: string;
  diff_summary?: string | null;
  rollback_mode: RollbackMode;
  rollback_ready: boolean;
  accepted?: boolean;
  rolled_back?: boolean;
  metrics?: Record<string, unknown> | null;
  evidence_paths?: string[];
  updated_at?: string;
}

export interface EdaTarget {
  connection_id: string;
  eda: string;
  kind: "local" | "ssh";
  host?: string | null;
  command: string[];
}

export interface VNextServerInfo {
  host: string;
  port: number;
  token: string;
  api_url: string;
  mcp_url: string;
  sse_url: string;
  pid?: number;
  version?: string;
}

export interface DshPluginConfig {
  apiUrl?: string;
  token?: string;
  serverStatePath?: string;
  autoInjectContext?: boolean;
  autoStartRuntime?: boolean;
  pythonBin?: string;
  pythonPath?: string;
  registryPath?: string;
  runtimeHome?: string;
  syncInterval?: number;
}
