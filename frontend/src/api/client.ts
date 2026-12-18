import type {
  AlertSanitizationTestResponse,
  ApprovalsStateResponse,
  AuditExplorerResponse,
  BenchmarksResponse,
  DisruptionInvestigationResponse,
  ERPStateResponse,
  GraphImpactResponse,
  InteractivePerturbationResponse,
  NormType,
  OverviewResponse,
  RobustnessLabResponse,
  StrategyComparisonResponse,
  UserRole,
} from "../types/veritas";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`API ${resp.status}: ${text}`);
  }
  return (await resp.json()) as T;
}

export const veritasApi = {
  getOverview: () => requestJson<OverviewResponse>("/api/v1/overview"),

  getErpState: () => requestJson<ERPStateResponse>("/api/v1/erp/state"),

  runScenario: (payload: {
    scenario_type: "prot_001" | "small_v1" | "medium_v1";
    seed: number;
    sim_replications: number;
    epsilon_regret: number;
    custom_alert_text?: string | null;
  }) =>
    requestJson<OverviewResponse>("/api/v1/scenarios/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDisruption: () =>
    requestJson<DisruptionInvestigationResponse>("/api/v1/disruptions/current"),

  testAlertSanitization: (raw_alert_text: string) =>
    requestJson<AlertSanitizationTestResponse>("/api/v1/disruptions/test-alert", {
      method: "POST",
      body: JSON.stringify({ raw_alert_text }),
    }),

  getGraphImpact: () => requestJson<GraphImpactResponse>("/api/v1/graph/impact"),

  getStrategies: () => requestJson<StrategyComparisonResponse>("/api/v1/strategies"),

  getRobustness: () => requestJson<RobustnessLabResponse>("/api/v1/robustness"),

  perturbRobustness: (payload: {
    delta_incumbent_lead_time_days: number;
    delta_backup_unit_price_usd: number;
    epsilon_regret: number;
    norm_type: NormType;
  }) =>
    requestJson<InteractivePerturbationResponse>("/api/v1/robustness/perturb", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getApprovals: () => requestJson<ApprovalsStateResponse>("/api/v1/approvals"),

  resolveApproval: (
    approvalId: string,
    payload: {
      approver_id: string;
      approver_role: UserRole;
      approved: boolean;
      note: string;
      execute_if_approved: boolean;
      idempotency_key: string;
    },
  ) =>
    requestJson<ApprovalsStateResponse>(`/api/v1/approvals/${approvalId}/resolve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAudit: () => requestJson<AuditExplorerResponse>("/api/v1/audit"),

  getBenchmarks: () => requestJson<BenchmarksResponse>("/api/v1/benchmarks"),
};
