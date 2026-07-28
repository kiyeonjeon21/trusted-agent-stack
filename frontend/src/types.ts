export type EventStatus = "started" | "passed" | "failed" | "completed" | "info";

export interface RunEvent {
  sequence: number;
  stage: string;
  status: EventStatus;
  elapsed_ms: number;
  summary: string;
  details: Record<string, unknown>;
}

export interface Action {
  tool: string;
  arguments: Record<string, unknown>;
}

export interface Check {
  name: string;
  source: string;
  status: "pass" | "fail" | "error";
  criterion: string;
  reason: string;
  score: number | null;
  elapsed_ms: number;
}

export interface Receipt {
  run_id: string;
  mode: string;
  model: {
    provider: string;
    model: string;
    cached: boolean;
  };
  proposal: Action;
  final_action: Action;
  final_status: string;
  checks: Check[];
  repair_attempts: unknown[];
  evidence: Array<{
    source: string;
    page: number;
    bbox: number[] | null;
  }>;
  timings_ms: Record<string, number>;
  costs: {
    generation_usd: number;
    verification_usd: number;
  };
}

export interface Health {
  status: "ready" | "degraded";
  guardian: {
    ready: boolean;
    model: string;
    local: boolean;
  };
  scenario: {
    ready: boolean;
    name: string;
  };
  frontier: {
    mode: string;
    provider?: string;
    model?: string;
    cache_entries?: number;
    ready?: boolean;
  };
}
