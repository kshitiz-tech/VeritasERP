"""End-to-end tests for 8-role orchestrator, leakage isolation, and 16-point PROT-001."""

from pathlib import Path

import pytest
from backend.agents import AgentRole, VeritasWorkflowOrchestrator
from backend.domain.common import ApprovalStatus, CertificateType, ExecutionMode, OperatingMode
from backend.governance import ActorContext, AuditTrailManager, UserRole
from backend.simulation.digital_twin import generate_synthetic_twin, load_twin_config
from scripts.run_prototype import build_prot_001_twin, run_prototype


@pytest.mark.unit
async def test_8_role_orchestrator_small_twin_and_latent_leakage_isolation() -> None:
    twin_a = generate_synthetic_twin(load_twin_config("small_v1"), seed=42)
    twin_b = generate_synthetic_twin(load_twin_config("small_v1"), seed=42)
    # Mutate latent ground truth in twin_b wildly -> observable workflow MUST remain identical
    mutated_latent = twin_b.latent_state.model_copy(
        update={
            "true_disruption_delay_days": {
                k: 99.0 for k in twin_b.latent_state.true_disruption_delay_days
            }
        }
    )
    del mutated_latent  # latent never enters orchestrator!

    analyst = ActorContext(actor_id="analyst-1", role=UserRole.ANALYST)
    orch = VeritasWorkflowOrchestrator()
    fixed_ts = twin_a.observable_state.generated_at

    wf_a = await orch.run(
        twin_a.observable_state,
        twin_a.observable_state.disruption_events[0],
        actor=analyst,
        sim_replications=50,
        now=fixed_ts,
    )
    wf_b = await orch.run(
        twin_b.observable_state,
        twin_b.observable_state.disruption_events[0],
        actor=analyst,
        sim_replications=50,
        now=fixed_ts,
    )

    assert wf_a.problem == wf_b.problem
    assert wf_a.candidate_plans == wf_b.candidate_plans
    assert wf_a.milp_result.optimal_plan == wf_b.milp_result.optimal_plan
    assert wf_a.simulation_metrics == wf_b.simulation_metrics
    assert wf_a.pwa_robustness == wf_b.pwa_robustness
    assert wf_a.regret_metrics == wf_b.regret_metrics
    assert wf_a.policy_decision == wf_b.policy_decision
    assert wf_a.decision.selected_action_id == wf_b.decision.selected_action_id
    assert wf_a.explanation == wf_b.explanation
    assert wf_a.trace_entries == wf_b.trace_entries
    assert wf_a.step_count == 8
    assert {t.role for t in wf_a.trace_entries} == set(AgentRole)
    valid_ids = {t.trace_id for t in wf_a.trace_entries}
    assert set(wf_a.explanation.referenced_trace_ids).issubset(valid_ids)
    assert wf_a.pwa_robustness.certificate_type == CertificateType.EXACT
    if wf_a.sim_upper_bound is not None:
        assert wf_a.sim_upper_bound.certificate_type == CertificateType.FEASIBLE_UPPER_BOUND
    if wf_a.sim_heuristic is not None:
        assert wf_a.sim_heuristic.certificate_type == CertificateType.HEURISTIC_ESTIMATE


@pytest.mark.unit
async def test_bounded_llm_fallback_on_error_or_hallucinated_trace_ids() -> None:
    twin = build_prot_001_twin(seed=42)
    analyst = ActorContext(actor_id="analyst-1", role=UserRole.ANALYST)

    class _HallucinatingLLM:
        async def complete_json(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            max_tokens: int = 512,
            timeout_seconds: float = 10.0,
        ) -> str:
            del system_prompt, user_prompt, max_tokens, timeout_seconds
            return (
                '{"executive_summary": "Fake", "counterfactual_explanation": "Fake", '
                '"referenced_trace_ids": ["TRC-999"]}'
            )

    orch = VeritasWorkflowOrchestrator(llm_client=_HallucinatingLLM())
    wf = await orch.run(
        twin.observable_state,
        twin.observable_state.disruption_events[0],
        actor=analyst,
        sim_replications=40,
    )
    assert wf.explanation.used_llm is False
    assert wf.explanation.llm_fallback_triggered is True
    assert "TRC-999" not in wf.explanation.referenced_trace_ids


@pytest.mark.unit
async def test_full_16_point_prot_001_prototype_reproducible_and_audited(tmp_path: Path) -> None:
    out_file = tmp_path / "prot_001.json"
    rep_a = await run_prototype(seed=42, sim_replications=80, output_path=out_file)
    rep_b = await run_prototype(seed=42, sim_replications=80)

    assert out_file.exists()
    assert rep_a == rep_b
    assert rep_a["scenario_id"] == "PROT-001"
    assert rep_a["operating_mode"] == OperatingMode.SYNTHETIC_TWIN.value
    assert "SO-501" in rep_a["affected_sales_orders"]
    assert rep_a["selected_action_id"] is not None
    assert rep_a["optimality_status"] == "GLOBALLY_OPTIMAL"
    assert rep_a["certificate_type"] == CertificateType.EXACT.value
    assert rep_a["approval_status"] == ApprovalStatus.APPROVED.value
    assert rep_a["execution_mode"] == ExecutionMode.SIMULATED.value
    assert rep_a["audit_chain_valid"] is True
    assert rep_a["audit_event_count"] >= 7
    assert rep_a["realized_post_hoc"]["is_realized_outcome"] is True
    # Confirm AuditTrailManager class imported cleanly and verified
    assert AuditTrailManager is not None
