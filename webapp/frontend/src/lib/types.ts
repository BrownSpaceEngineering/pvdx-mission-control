export type JobState =
  | "pending_review"
  | "rejected"
  | "queued"
  | "sending"
  | "delivered"
  | "transmitted"
  | "failed"
  | "cancelled"
  | "expired";

export type Job = {
  id: string;
  kind: "image" | "command";
  command: string | null;
  command_label: string | null;
  args: Record<string, unknown> | null;
  size: number;
  priority: number;
  state: JobState;
  submitted_by: string;
  reviewed_by: string | null;
  review_note: string | null;
  attempt: number;
  bytes_done: number;
  error: string | null;
  created_at: string;
  updated_at: string;
  expires_at: string | null;
  dispatched_at: string | null;
  last_status_at: string | null;
  stalled: boolean;
};

export type Submission = {
  id: string;
  state: JobState;
  status_text: string;
  final: boolean;
  created_at: string;
  updated_at: string;
};

export type Pass = {
  id: number;
  started_at: string;
  started_by: string;
  ends_at: string;
  byte_budget: number;
  bytes_sent: number;
};

export type Overview = {
  now: string;
  user: string;
  ground_station: {
    online: boolean;
    last_seen: string | null;
    info: Record<string, unknown> | null;
    error: string | null;
  };
  pass: Pass | null;
  in_flight: Job | null;
  counts: Partial<Record<JobState, number>>;
  limits: { pass_max_minutes: number; pass_byte_budget: number; dispatch_deadline_seconds: number };
};

export type CommandField = {
  name: string;
  label: string;
  kind: "int" | "float" | "bool" | "choice" | "unix_time";
  help: string;
  minimum: number | null;
  maximum: number | null;
  choices: { value: number; label: string }[];
  default: unknown;
};

export type CatalogCommand = {
  name: string;
  label: string;
  data_bytes: number;
  fields: CommandField[];
  risky: boolean;
  available: boolean;
  unavailable_reason: string;
  note: string;
};

export type Downlink = {
  id: string;
  kind: string;
  format: string | null;
  width: number | null;
  height: number | null;
  size: number;
  received_at: string;
  info: Record<string, unknown>;
  previewable: boolean;
};

export type AuditEntry = {
  id: number;
  at: string;
  actor: string;
  action: string;
  job_id: string | null;
  detail: Record<string, unknown>;
};
