export type OrbState = "idle" | "thinking" | "error";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface DatabaseStats {
  db_path: string;
  exists: boolean;
  sqlite_version: string;
  session_count: number;
  event_count: number;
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
