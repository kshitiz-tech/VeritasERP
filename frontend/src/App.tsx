import { useCallback, useEffect, useState } from "react";
import {
  Avatar,
  BusyIndicator,
  Button,
  MessageStrip,
  ObjectStatus,
  ShellBar,
  ShellBarBranding,
  SideNavigation,
  SideNavigationItem,
} from "@ui5/webcomponents-react";
import { veritasApi } from "./api/client";
import { ApprovalCenterPage } from "./pages/ApprovalCenterPage";
import { AuditExplorerPage } from "./pages/AuditExplorerPage";
import { BenchmarksPage } from "./pages/BenchmarksPage";
import { DependencyGraphPage } from "./pages/DependencyGraphPage";
import { DisruptionInvestigationPage } from "./pages/DisruptionInvestigationPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RobustnessLaboratoryPage } from "./pages/RobustnessLaboratoryPage";
import { StrategyComparisonPage } from "./pages/StrategyComparisonPage";
import type {
  ApprovalsStateResponse,
  AuditExplorerResponse,
  BenchmarksResponse,
  DisruptionInvestigationResponse,
  ERPStateResponse,
  GraphImpactResponse,
  OverviewResponse,
  RobustnessLabResponse,
  StrategyComparisonResponse,
} from "./types/veritas";

type NavKey =
  | "overview"
  | "disruption"
  | "graph"
  | "strategies"
  | "robustness"
  | "approvals"
  | "audit"
  | "benchmarks";

interface WorkspaceBundle {
  overview: OverviewResponse;
  erpState: ERPStateResponse;
  disruption: DisruptionInvestigationResponse;
  graph: GraphImpactResponse;
  strategies: StrategyComparisonResponse;
  robustness: RobustnessLabResponse;
  approvals: ApprovalsStateResponse;
  audit: AuditExplorerResponse;
  benchmarks: BenchmarksResponse;
}

export default function App() {
  const [activeNav, setActiveNav] = useState<NavKey>("overview");
  const [bundle, setBundle] = useState<WorkspaceBundle | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [
        overview,
        erpState,
        disruption,
        graph,
        strategies,
        robustness,
        approvals,
        audit,
        benchmarks,
      ] = await Promise.all([
        veritasApi.getOverview(),
        veritasApi.getErpState(),
        veritasApi.getDisruption(),
        veritasApi.getGraphImpact(),
        veritasApi.getStrategies(),
        veritasApi.getRobustness(),
        veritasApi.getApprovals(),
        veritasApi.getAudit(),
        veritasApi.getBenchmarks(),
      ]);
      setBundle({
        overview,
        erpState,
        disruption,
        graph,
        strategies,
        robustness,
        approvals,
        audit,
        benchmarks,
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to connect to VeritasERP backend API (/api/v1/*).",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleApprovalUpdated = (nextApprovals: ApprovalsStateResponse) => {
    setBundle((prev) => (prev ? { ...prev, approvals: nextApprovals } : prev));
    void veritasApi.getAudit().then((audit) => {
      setBundle((prev) => (prev ? { ...prev, audit } : prev));
    });
  };

  const pendingCount =
    bundle?.approvals.approvals.filter((a) => a.status === "PENDING_APPROVAL").length ?? 0;

  return (
    <div className="fiori-shell-wrap">
      <ShellBar
        branding={<ShellBarBranding>VeritasERP · S/4HANA Control Tower</ShellBarBranding>}
        primaryTitle={
          bundle
            ? `${bundle.overview.scenario_id} (seed=${bundle.overview.seed})`
            : "Supply Chain Decision Cockpit"
        }
        secondaryTitle={
          bundle ? `Mode: ${bundle.overview.operating_mode}` : "Connecting..."
        }
        showNotifications
        notificationsCount={pendingCount > 0 ? String(pendingCount) : undefined}
        onNotificationsClick={() => setActiveNav("approvals")}
        profile={<Avatar initials="VE" colorScheme="Accent6" />}
      />

      <div className="app-layout">
        <aside className="app-sidebar">
          <div>
            <div className="sidebar-section-label">SAP Fiori Launchpad Views</div>
            <SideNavigation
              onSelectionChange={(e) => {
                const key = e.detail.item.dataset.key as NavKey | undefined;
                if (key) setActiveNav(key);
              }}
            >
              <SideNavigationItem
                text="Control Tower Overview"
                icon="home"
                data-key="overview"
                selected={activeNav === "overview"}
              />
              <SideNavigationItem
                text="Disruption & Forecast Triage"
                icon="alert"
                data-key="disruption"
                selected={activeNav === "disruption"}
              />
              <SideNavigationItem
                text="Supply Network Graph"
                icon="org-chart"
                data-key="graph"
                selected={activeNav === "graph"}
              />
              <SideNavigationItem
                text="Mitigation Strategy Cockpit"
                icon="compare"
                data-key="strategies"
                selected={activeNav === "strategies"}
              />
              <SideNavigationItem
                text="Decision Robustness Lab"
                icon="lab"
                data-key="robustness"
                selected={activeNav === "robustness"}
              />
              <SideNavigationItem
                text={`Workflow Inbox (${pendingCount})`}
                icon="inbox"
                data-key="approvals"
                selected={activeNav === "approvals"}
              />
              <SideNavigationItem
                text="Audit & Compliance Log"
                icon="history"
                data-key="audit"
                selected={activeNav === "audit"}
              />
              <SideNavigationItem
                text="Process Mining & Benchmarks"
                icon="bar-chart"
                data-key="benchmarks"
                selected={activeNav === "benchmarks"}
              />
            </SideNavigation>
          </div>

          <div className="sidebar-footer stack-sm">
            <div>
              <ObjectStatus state={bundle ? "Positive" : "Negative"} showDefaultIcon>
                {bundle ? "SAP / API CONNECTED" : "API OFFLINE"}
              </ObjectStatus>
            </div>
            {bundle && (
              <>
                <div>
                  Audit Chain:{" "}
                  <strong>{bundle.overview.audit_chain_valid ? "SHA-256 VALID" : "BROKEN"}</strong>{" "}
                  ({bundle.overview.audit_event_count})
                </div>
                <div>
                  Optimal Plan: <strong>{bundle.overview.selected_action_id ?? "NONE"}</strong>
                </div>
              </>
            )}
            <Button design="Transparent" icon="refresh" onClick={() => void loadAll()}>
              Synchronize State
            </Button>
          </div>
        </aside>

        <main className="app-content">
          {error && (
            <MessageStrip design="Negative" style={{ marginBottom: "1rem" }}>
              {error} — Start both backend & frontend together with <code>make dev</code>.
            </MessageStrip>
          )}
          {loading && !bundle && <BusyIndicator active size="L" />}
          {bundle && (
            <>
              {activeNav === "overview" && (
                <OverviewPage
                  data={bundle.overview}
                  erpState={bundle.erpState}
                  onRefresh={loadAll}
                />
              )}
              {activeNav === "disruption" && (
                <DisruptionInvestigationPage data={bundle.disruption} />
              )}
              {activeNav === "graph" && <DependencyGraphPage data={bundle.graph} />}
              {activeNav === "strategies" && (
                <StrategyComparisonPage data={bundle.strategies} />
              )}
              {activeNav === "robustness" && (
                <RobustnessLaboratoryPage data={bundle.robustness} />
              )}
              {activeNav === "approvals" && (
                <ApprovalCenterPage
                  data={bundle.approvals}
                  onUpdated={handleApprovalUpdated}
                />
              )}
              {activeNav === "audit" && <AuditExplorerPage data={bundle.audit} />}
              {activeNav === "benchmarks" && <BenchmarksPage data={bundle.benchmarks} />}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
