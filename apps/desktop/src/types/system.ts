export type OrbState =
  | "idle"
  | "thinking"
  | "planning"
  | "executing"
  | "awaiting_approval"
  | "completed"
  | "error";

export type AppView = "assistant" | "activity" | "settings";

export type TaskStatus =
  | "pending"
  | "planning"
  | "running"
  | "waiting_for_approval"
  | "completed"
  | "failed"
  | "cancelled";

export type StepStatus =
  | "pending"
  | "ready"
  | "running"
  | "waiting_for_approval"
  | "completed"
  | "failed"
  | "skipped"
  | "cancelled";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface DatabaseStats {
  db_path: string;
  exists: boolean;
  sqlite_version: string;
  schema_version?: number;
  session_count: number;
  event_count: number;
  task_count?: number;
}

export interface ActivityEvent {
  id: number;
  session_id: string | null;
  event_type: string;
  source: string;
  message: string;
  created_at: string;
}

export interface StatusResponse {
  status: string;
  orb_state: OrbState;
  version: string;
  host: string;
  port: number;
  session_id: string;
  uptime_seconds: number;
  database: DatabaseStats;
  recent_events: ActivityEvent[];
}

export interface ToolCheck {
  name: string;
  available: boolean;
  version: string | null;
  path: string | null;
  details: string | null;
}

export interface DiagnosticsResponse {
  collected_at: string;
  platform: {
    system: string;
    release: string;
    machine: string;
  };
  readiness: {
    core_backend: boolean;
    local_ai: boolean;
  };
  database: DatabaseStats;
  tools: ToolCheck[];
}

export interface TaskStep {
  id: string;
  task_id: string;
  step_index: number;
  title: string;
  description: string;
  action_type: string;
  status: StepStatus;
  result: Record<string, unknown> | null;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface TaskRecord {
  id: string;
  session_id: string | null;
  command: string;
  title: string;
  task_type: string;
  status: TaskStatus;
  current_step_index: number | null;
  current_step: TaskStep | null;
  steps: TaskStep[];
  progress: {
    completed_steps: number;
    total_steps: number;
  };
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  result: Record<string, unknown> | null;
  error: string | null;
}
