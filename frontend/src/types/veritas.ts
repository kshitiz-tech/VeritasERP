export type OperatingMode =
  | "SYNTHETIC_TWIN"
  | "SAP_SANDBOX"
  | "PUBLIC_DATASET"
  | "SAP_LIVE";

export type CertificateType =
  | "EXACT"
  | "CERTIFIED_LOWER_BOUND"
  | "FEASIBLE_UPPER_BOUND"
  | "HEURISTIC_ESTIMATE";

export type VerificationVerdict =
  | "PROCEED_WITH_APPROVAL"
  | "PROCEED_LOW_RISK"
  | "REQUEST_INFORMATION"
  | "ESCALATE_HUMAN"
  | "RECALCULATE"
  | "ABSTAIN";

export type NormType = "L1" | "L2" | "LINF" | "MAHALANOBIS";

export type UserRole =
  | "VIEWER"
  | "ANALYST"
  | "PROCUREMENT_MANAGER"
  | "PLANT_DIRECTOR"
  | "ADMIN";

export interface SourceProvenance {
  source_type: string;
  system_id: string;
  endpoint: string;
  retrieved_at: string;
  is_simulated: boolean;
  notes?: string | null;
}

export interface UncertaintyMetadata {
  std_error?: number | null;
  lower_95?: number | null;
  upper_95?: number | null;
  completeness_score: number;
  distribution_family?: string | null;
  is_imputed: boolean;
}

export interface Supplier {
  id: string;
  name: string;
  country: string;
  reliability_score: number;
  base_lead_time_days: number;
  lead_time_std_days: number;
  switching_cost: { amount: number; currency: string };
  min_order_quantity: number;
  max_capacity_units: number;
  is_eligible: boolean;
  provenance: SourceProvenance;
}

export interface Material {
  id: string;
  sku: string;
  name: string;
  base_unit: string;
  standard_unit_cost: { amount: number; currency: string };
  is_critical: boolean;
  substitute_material_ids: string[];
  provenance: SourceProvenance;
}

export interface InventoryRecord {
  id: string;
  material_id: string;
  warehouse_id: string;
  quantity_on_hand: { value: number; unit: string };
  reserved_quantity: { value: number; unit: string };
  stock_type: string;
  provenance: SourceProvenance;
  uncertainty: UncertaintyMetadata;
}

export interface PurchaseOrder {
  id: string;
  supplier_id: string;
  order_date: string;
  currency: string;
  status: string;
  items: Array<{
    item_number: string;
    material_id: string;
    quantity: { value: number; unit: string };
    unit_price: { amount: number; currency: string };
    expected_delivery_date: string;
  }>;
  provenance: SourceProvenance;
}

export interface ProductionOrder {
  id: string;
  facility_id: string;
  material_id: string;
  target_quantity: { value: number; unit: string };
  due_date: string;
  priority: number;
  status: string;
}

export interface SalesOrder {
  id: string;
  customer_id: string;
  material_id: string;
  ordered_quantity: { value: number; unit: string };
  unit_revenue: { amount: number; currency: string };
  due_date: string;
  late_penalty_per_day: { amount: number; currency: string };
  max_tolerable_delay_days: number;
  priority: number;
}

export interface ERPStateResponse {
  operating_mode: OperatingMode;
  scenario_id: string;
  seed: number;
  suppliers: Supplier[];
  materials: Material[];
  inventory_records: InventoryRecord[];
  purchase_orders: PurchaseOrder[];
  production_orders: ProductionOrder[];
  sales_orders: SalesOrder[];
  sap_sandbox_recorded_suppliers: Supplier[];
  sap_sandbox_recorded_materials: Material[];
  sap_sandbox_recorded_orders: PurchaseOrder[];
  sap_sandbox_notice: string;
}

export interface DisruptionEvent {
  id: string;
  disruption_type: string;
  severity: number;
  affected_entity_type: string;
  affected_entity_id: string;
  estimated_delay_days: number;
  capacity_reduction_fraction: number;
  description: string;
  reported_at: string;
  is_untrusted_text: boolean;
  provenance: SourceProvenance;
  uncertainty: UncertaintyMetadata;
}

export interface ProcessMiningSummary {
  dataset_name: string;
  source_file: string;
  mining_engine: string;
  total_cases: number;
  total_events: number;
  conformance_fitness: number;
  deviation_rate: number;
  mean_case_duration_days: number;
  p95_case_duration_days: number;
  bottleneck_edge?: {
    source_activity: string;
    target_activity: string;
    frequency: number;
    mean_duration_days: number;
    p95_duration_days: number;
  } | null;
  dfg_edges: Array<{
    source_activity: string;
    target_activity: string;
    frequency: number;
    mean_duration_days: number;
    p95_duration_days: number;
  }>;
  top_variants: Array<{
    activities: string[];
    case_count: number;
    fraction: number;
  }>;
}

export interface OverviewResponse {
  operating_mode: OperatingMode;
  scenario_id: string;
  seed: number;
  provider_capabilities: {
    can_read: boolean;
    can_write: boolean;
    has_full_supply_graph: boolean;
    has_inventory: boolean;
    has_bom: boolean;
    has_production_orders: boolean;
    notes: string;
  };
  entity_counts: Record<string, number>;
  active_disruption: DisruptionEvent;
  selected_action_id: string | null;
  optimal_cost_amount: number | null;
  optimal_cost_currency: string;
  verification_verdict: VerificationVerdict;
  pwa_exact_radius: number;
  is_infinite_radius: boolean;
  audit_event_count: number;
  audit_chain_valid: boolean;
  process_mining_summary: ProcessMiningSummary | null;
}

export interface DecisionTraceEntry {
  trace_id: string;
  role: string;
  tool_name: string;
  summary: string;
  metrics: Record<string, number | string | boolean>;
  timestamp: string;
}

export interface GroundedExplanation {
  executive_summary: string;
  counterfactual_explanation: string;
  citations: Array<{
    trace_id: string;
    field_key: string;
    value: number | string | boolean;
  }>;
  referenced_trace_ids: string[];
  used_llm: boolean;
  llm_fallback_triggered: boolean;
}

export interface PredictionDiagnostics {
  delay_prediction: {
    point_estimate: number;
    std_error: number;
    lower_95: number;
    upper_95: number;
    model_name: string;
    sample_size: number;
  };
  delay_eval: {
    mae: number;
    rmse: number;
    empirical_coverage_95: number;
    mean_interval_width: number;
    n_test: number;
  };
  demand_forecast: {
    point_estimate: number;
    std_error: number;
    lower_95: number;
    upper_95: number;
    model_name: string;
    sample_size: number;
  };
  stockout_risk: {
    probability: number;
    lower_95: number;
    upper_95: number;
    model_name: string;
    sample_size: number;
  };
  stockout_calibration: {
    brier_score: number;
    expected_calibration_error: number;
    n_test: number;
  };
  disruption_risk: {
    probability: number;
    lower_95: number;
    upper_95: number;
    model_name: string;
    sample_size: number;
  };
}

export interface DisruptionInvestigationResponse {
  operating_mode: OperatingMode;
  scenario_id: string;
  disruption: DisruptionEvent;
  injection_signals_detected: string[];
  completeness_score: number;
  prediction_diagnostics: PredictionDiagnostics;
  trace_entries: DecisionTraceEntry[];
  explanation: GroundedExplanation;
}

export interface AlertSanitizationTestResponse {
  sanitized: {
    source_label: string;
    sanitized_text: string;
    wrapped_for_llm: string;
    injection_signals_detected: string[];
    was_truncated: boolean;
  };
  proposal: {
    disruption_type: string;
    affected_entity_type: string;
    affected_entity_id: string;
    estimated_delay_days: number;
    severity: number;
    sanitized_description: string;
    injection_signals_detected: string[];
    validated_against_erp_master: boolean;
  };
}

export interface GraphNodeView {
  node_id: string;
  entity_id: string;
  node_type: string;
  hop_distance: number | null;
  propagated_delay_days: number;
  slack_days: number | null;
  importance_score: number;
  is_on_critical_path: boolean;
  is_source: boolean;
}

export interface GraphEdgeView {
  source: string;
  target: string;
  edge_type: string;
}

export interface GraphImpactResponse {
  operating_mode: OperatingMode;
  propagation: {
    disruption_id: string;
    source_node_id: string;
    affected_materials: string[];
    affected_purchase_orders: string[];
    affected_production_orders: string[];
    affected_sales_orders: string[];
    affected_customers: string[];
    critical_path_node_ids: string[];
    max_propagated_delay_days: number;
    total_revenue_at_risk: number;
    max_daily_penalty_exposure: number;
    cycles_detected: string[][];
  };
  nodes: GraphNodeView[];
  edges: GraphEdgeView[];
  alternative_suppliers: Array<{
    supplier_id: string;
    supplier_name: string;
    material_id: string;
    lead_time_days: number;
    lead_time_std_days: number;
    reliability_score: number;
    switching_cost: number;
    min_order_quantity: number;
    max_capacity_units: number;
    has_active_po: boolean;
  }>;
  substitute_inventory: Array<{
    material_id: string;
    is_substitute_material: boolean;
    warehouse_id: string;
    warehouse_name: string;
    unrestricted_available: number;
    holding_cost_per_unit_day: number;
    completeness_score: number;
  }>;
}

export interface MitigationAllocationPlan {
  plan_id: string;
  action_type: string;
  title: string;
  order_quantities_normal: Record<string, number>;
  order_quantities_expedited: Record<string, number>;
  transfer_quantities: Record<string, number>;
  selected_suppliers: string[];
  expedited_suppliers: string[];
  deterministic_cost: number;
  cost_breakdown: Record<string, number>;
  material_ready_days: number;
  completion_days: number;
  expected_delay_days: number;
  shortfall_units: number;
  feasibility_status: "FEASIBLE" | "INFEASIBLE";
  violated_constraints: string[];
}

export interface SimulationMetrics {
  plan_id: string;
  action_type: string;
  num_replications: number;
  seed: number;
  use_common_random_numbers: boolean;
  expected_total_cost: number;
  cost_variance: number;
  cost_std: number;
  cost_ci_95_low: number;
  cost_ci_95_high: number;
  expected_delivery_delay_days: number;
  stockout_probability: number;
  sla_miss_probability: number;
  expected_revenue_impact: number;
  cvar_95_cost: number;
  resource_utilization: number;
  is_realized_outcome: boolean;
  estimation_method: string;
}

export interface StrategyComparisonResponse {
  operating_mode: OperatingMode;
  problem: {
    instance_id: string;
    material_id: string;
    required_quantity: number;
    on_hand_usable_units: number;
    sales_due_date_days: number;
    hard_sla_deadline_days: number;
    late_penalty_per_day: number;
  };
  candidate_plans: MitigationAllocationPlan[];
  feasible_plans: MitigationAllocationPlan[];
  rejected_plans: MitigationAllocationPlan[];
  milp_result: {
    solver_name: string;
    optimality_status: string;
    solve_time_seconds: number;
    optimality_gap: number | null;
    optimal_plan: MitigationAllocationPlan | null;
    notes: string;
  };
  oracle_result: {
    solver_name: string;
    optimality_status: string;
    solve_time_seconds: number;
    optimality_gap: number | null;
    optimal_plan: MitigationAllocationPlan | null;
  } | null;
  simulation_metrics: SimulationMetrics[];
  crn_diagnostics: {
    compared_plan_ids: [string, string];
    num_trials: number;
    replications_per_trial: number;
    crn_diff_variance: number;
    independent_diff_variance: number;
    variance_reduction_pct: number;
  } | null;
}

export interface PairwiseFlipResult {
  rival_action_id: string;
  mechanism: string;
  radius: number;
  counterfactual_delta: number[] | null;
  margin_at_nominal: number;
  is_finite: boolean;
  notes: string;
}

export interface RobustnessAnalysisResult {
  stage: string;
  selected_action_id: string | null;
  nominal_cost: number | null;
  certificate_type: CertificateType;
  is_certified_lower_bound: boolean;
  norm_type: NormType;
  radius: number;
  is_infinite_radius: boolean;
  epsilon_regret_threshold: number;
  flip_mechanism: string;
  closest_rival_action_id: string | null;
  violated_constraint_label: string | null;
  counterfactual_delta: number[] | null;
  counterfactual_state: number[] | null;
  dominant_parameter: string | null;
  parameter_contributions: Record<string, number>;
  pairwise_results?: PairwiseFlipResult[];
  scaling_description: string;
  counterfactual_summary: string;
}

export interface SliderBound {
  parameter_name: string;
  unit: string;
  nominal_value: number;
  scale: number;
  min_delta: number;
  max_delta: number;
  step: number;
}

export interface PhaseGridPoint {
  delta_lead_time_days: number;
  delta_backup_unit_price_usd: number;
  winner_id: string | null;
  is_nominal_winner_feasible: boolean;
  norm_l2: number;
  realized_regret: number;
}

export interface EpsilonCurvePoint {
  epsilon: number;
  epsilon_radius: number;
  is_infinite: boolean;
}

export interface RobustnessLabResponse {
  operating_mode: OperatingMode;
  parameter_names: string[];
  units_map: Record<string, string>;
  slider_bounds: SliderBound[];
  pwa_exact: RobustnessAnalysisResult;
  epsilon_exact: RobustnessAnalysisResult | null;
  sim_upper_bound: RobustnessAnalysisResult | null;
  sim_heuristic: RobustnessAnalysisResult | null;
  regret_metrics: {
    nominal_winner_id: string | null;
    epsilon_threshold: number;
    expected_regret: number;
    cvar_95_regret: number;
    max_observed_regret: number;
    infeasibility_probability: number;
    flip_probability: number;
    num_samples: number;
  };
  policy_decision: {
    verdict: VerificationVerdict;
    effective_radius: number;
    certificate_type: CertificateType;
    is_certified_lower_bound: boolean;
    voi_ranking: Array<{
      parameter_name: string;
      attribution_share: number;
      abs_delta_at_boundary: number;
      is_imputed_or_uncertain: boolean;
    }>;
    reasons: string[];
  };
  sensitivity_sweep: Array<{
    delta_lead_time_days: number;
    costs_by_plan_id: Record<string, number>;
    feasible_by_plan_id: Record<string, boolean>;
  }>;
  phase_grid: PhaseGridPoint[];
  epsilon_curve: EpsilonCurvePoint[];
  unit_invariance_check: {
    radius_days: number;
    radius_hours: number;
    abs_difference: number;
    is_invariant: boolean;
  } | null;
  mahalanobis_radius: number | null;
  mahalanobis_chi2_coverage: number | null;
  chebyshev_coverage_lower_bound: number | null;
}

export interface InteractivePerturbationResponse {
  norm_type: NormType;
  standardized_radius: number;
  exact_radius: number;
  epsilon_radius: number;
  is_infinite_exact_radius: boolean;
  is_infinite_epsilon_radius: boolean;
  within_exact_ball: boolean;
  within_epsilon_ball: boolean;
  nominal_winner_id: string | null;
  perturbed_winner_id: string | null;
  decision_flipped: boolean;
  nominal_winner_feasible_at_perturbed: boolean;
  realized_regret: number;
  regret_exceeds_epsilon: boolean;
  chi2_coverage_at_delta: number | null;
  parameter_contributions: Record<string, number>;
  action_evaluations: Array<{
    plan_id: string;
    action_type: string;
    perturbed_cost: number;
    is_feasible: boolean;
    violated_constraints: string[];
  }>;
}

export interface ApprovalRequest {
  id: string;
  decision_id: string;
  required_role: string;
  requested_by: string;
  status: string;
  rationale: string;
  financial_exposure: { amount: number; currency: string };
  created_at: string;
  expires_at: string;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string | null;
}

export interface ExecutionOutcome {
  action_id: string;
  execution_mode: string;
  operating_mode: OperatingMode;
  idempotency_key: string;
  dry_run_passed: boolean;
  provider_response: Record<string, string>;
  executed_at: string;
}

export interface ApprovalsStateResponse {
  operating_mode: OperatingMode;
  veritas_allow_sap_writes: boolean;
  selected_action: {
    id: string;
    action_type: string;
    title: string;
    estimated_cost?: { amount: number; currency: string } | null;
    feasibility_status: string;
  } | null;
  approvals: ApprovalRequest[];
  execution_outcomes: ExecutionOutcome[];
  post_hoc_realized: {
    is_realized_outcome: boolean;
    selected_action_id: string;
    realized_cost: number;
    realized_completion_days: number;
    realized_delay_days: number;
    realized_feasibility: string;
  } | null;
}

export interface AuditEvent {
  id: string;
  sequence_number: number;
  event_type: string;
  actor: string;
  operating_mode: OperatingMode;
  entity_type: string;
  entity_id: string;
  payload: Record<string, unknown>;
  payload_hash: string;
  prev_hash: string;
  timestamp: string;
}

export interface AuditExplorerResponse {
  operating_mode: OperatingMode;
  events: AuditEvent[];
  verification: {
    is_valid: boolean;
    total_events: number;
    verified_events: number;
    broken_sequence_number: number | null;
    failure_reason: string | null;
  };
}

export interface BenchmarksResponse {
  operating_mode: OperatingMode;
  process_mining_summary: ProcessMiningSummary | null;
  latest_run_telemetry: {
    scenario_id: string;
    seed: number;
    milp_solve_time_seconds: number;
    oracle_solve_time_seconds: number | null;
    optimality_gap: number | null;
    sim_replications: number;
    crn_enabled: boolean;
    pwa_exact_radius: number;
    epsilon_regret_radius: number | null;
    audit_chain_valid: boolean;
  };
  phase7_benchmark_suite_status: string;
  notice: string;
}
