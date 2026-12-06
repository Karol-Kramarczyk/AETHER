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
  message_count?: number;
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

export interface InstalledModelInfo {
  name: string;
  size_bytes: number | null;
  parameter_size: string | null;
  quantization: string | null;
  family: string | null;
}

export interface RecommendedModelInfo {
  name: string;
  license: string;
  approx_size: string;
  notes: string;
}

export interface AIStatusResponse {
  provider: string;
  provider_available: boolean;
  base_url: string;
  configured_model: string;
  model_available: boolean;
  ready: boolean;
  status_message: string | null;
  routing_warning: string | null;
  capabilities: {
    streaming: boolean;
    local: boolean;
    requires_network: boolean;
  };
  cloud_enabled: boolean;
  installed_models: InstalledModelInfo[];
  recommended_models: RecommendedModelInfo[];
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "system" | "user" | "assistant";
  content: string;
  model: string | null;
  created_at: string;
}

export interface ConversationResponse {
  conversation: {
    id: string;
    title: string;
    created_at: string;
    updated_at: string;
  };
  messages: ConversationMessage[];
}

export interface CommandRouteResponse {
  route: "task" | "chat";
  reason: string;
}

export type AIChatStreamEvent =
  | {
      event: "meta";
      data: {
        conversation_id: string;
        user_message: ConversationMessage;
        model: string;
        fits_vram: boolean;
        warning: string | null;
      };
    }
  | {
      event: "token";
      data: {
        delta: string;
        model: string;
      };
    }
  | {
      event: "done";
      data: {
        conversation_id: string;
        assistant_message: ConversationMessage;
        model: string;
        eval_count: number | null;
      };
    }
  | {
      event: "error";
      data: {
        detail: string;
      };
    };
