"""FastAPI application exposing all 8 VeritasERP enterprise views and controls."""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend.agents import AgentWorkflowState
from backend.api.schemas import (
    AlertSanitizationTestRequest,
    AlertSanitizationTestResponse,
    ApprovalsStateResponse,
    AuditExplorerResponse,
    BenchmarksResponse,
    DisruptionInvestigationResponse,
    ERPStateResponse,
    GraphImpactResponse,
    InteractivePerturbationRequest,
    InteractivePerturbationResponse,
    OverviewResponse,
    ResolveApprovalRequest,
    RobustnessLabResponse,
    ScenarioRunRequest,
    StrategyComparisonResponse,
)
from backend.api.state import WorkspaceSession
from backend.core.exceptions import GovernanceViolationError


def create_app(*, session: WorkspaceSession | None = None) -> FastAPI:
    """Create a configured FastAPI application instance."""
    app = FastAPI(
        title="VeritasERP API",
        version="0.1.0",
        description="Robustness-aware enterprise AI agent API for SAP supply chain mitigation",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    workspace = session if session is not None else WorkspaceSession()
    app.state.workspace = workspace

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "veritas-erp"}

    @app.get("/api/v1/overview", response_model=OverviewResponse)
    async def get_overview() -> OverviewResponse:
        return await workspace.get_overview()

    @app.get("/api/v1/erp/state", response_model=ERPStateResponse)
    async def get_erp_state() -> ERPStateResponse:
        return await workspace.get_erp_state()

    @app.post("/api/v1/scenarios/run", response_model=OverviewResponse)
    async def run_scenario(req: ScenarioRunRequest) -> OverviewResponse:
        try:
            wf: AgentWorkflowState = await workspace.run_scenario(req)
            del wf
            return await workspace.get_overview()
        except (GovernanceViolationError, ValueError, KeyError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/disruptions/current", response_model=DisruptionInvestigationResponse)
    async def get_current_disruption() -> DisruptionInvestigationResponse:
        return await workspace.get_disruption()

    @app.post("/api/v1/disruptions/test-alert", response_model=AlertSanitizationTestResponse)
    async def test_alert_sanitization(
        req: AlertSanitizationTestRequest,
    ) -> AlertSanitizationTestResponse:
        try:
            return await workspace.test_alert_sanitization(req)
        except GovernanceViolationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/v1/graph/impact", response_model=GraphImpactResponse)
    async def get_graph_impact() -> GraphImpactResponse:
        return await workspace.get_graph_impact()

    @app.get("/api/v1/strategies", response_model=StrategyComparisonResponse)
    async def get_strategies() -> StrategyComparisonResponse:
        return await workspace.get_strategies()

    @app.get("/api/v1/robustness", response_model=RobustnessLabResponse)
    async def get_robustness() -> RobustnessLabResponse:
        return await workspace.get_robustness()

    @app.post("/api/v1/robustness/perturb", response_model=InteractivePerturbationResponse)
    async def perturb_robustness(
        req: InteractivePerturbationRequest,
    ) -> InteractivePerturbationResponse:
        return await workspace.perturb_robustness(req)

    @app.get("/api/v1/approvals", response_model=ApprovalsStateResponse)
    async def get_approvals() -> ApprovalsStateResponse:
        return await workspace.get_approvals()

    @app.post("/api/v1/approvals/{approval_id}/resolve", response_model=ApprovalsStateResponse)
    async def resolve_approval(
        approval_id: str, req: ResolveApprovalRequest
    ) -> ApprovalsStateResponse:
        try:
            return await workspace.resolve_approval(approval_id, req)
        except GovernanceViolationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.get("/api/v1/audit", response_model=AuditExplorerResponse)
    async def get_audit() -> AuditExplorerResponse:
        return await workspace.get_audit()

    @app.get("/api/v1/benchmarks", response_model=BenchmarksResponse)
    async def get_benchmarks() -> BenchmarksResponse:
        return await workspace.get_benchmarks()

    return app


app = create_app()
