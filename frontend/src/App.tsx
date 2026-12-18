import { useCallback, useEffect, useState } from "react";
import {
  BusyIndicator,
  MessageStrip,
  ShellBar,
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
        disruption,
        graph,
        strategies,
        robustness,
        approvals,
        audit,
        benchmarks,
      ] = await Promise.all([
        veritasApi.getOverview(),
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

  return (
    <div>
      <ShellBar
        primaryTitle="VeritasERP"
        secondaryTitle={
          bundle
            ? `${bundle.overview.operating_mode} | ${bundle.overview.scenario_id} (seed=${bundle.overview.seed})`
            : "Robustness-Aware Enterprise AI Cockpit"
        }
      />
      <div className="app-layout">
        <aside className="app-sidebar">
          <SideNavigation
            onSelectionChange={(e) => {
              const key = e.detail.item.dataset.key as NavKey | undefined;
              if (key) setActiveNav(key);
            }}
          >
            <SideNavigationItem
              text="1. Enterprise Overview"
              icon="home"
              data-key="overview"
              selected={activeNav === "overview"}
            />
            <SideNavigationItem
              text="2. Disruption Investigation"
              icon="alert"
              data-key="disruption"
              selected={activeNav === "disruption"}
            />
            <SideNavigationItem
              text="3. Dependency Graph"
              icon="org-chart"
              data-key="graph"
              selected={activeNav === "graph"}
            />
            <SideNavigationItem
              text="4. Strategy Comparison"
              icon="compare"
              data-key="strategies"
              selected={activeNav === "strategies"}
            />
            <SideNavigationItem
              text="5. Robustness Laboratory"
              icon="lab"
              data-key="robustness"
              selected={activeNav === "robustness"}
            />
            <SideNavigationItem
              text="6. Approval Center"
              icon="approvals"
              data-key="approvals"
              selected={activeNav === "approvals"}
            />
            <SideNavigationItem
              text="7. Audit Explorer"
              icon="history"
              data-key="audit"
              selected={activeNav === "audit"}
            />
            <SideNavigationItem
              text="8. Benchmarks & PM"
              icon="bar-chart"
              data-key="benchmarks"
              selected={activeNav === "benchmarks"}
            />
          </SideNavigation>
        </aside>

        <main className="app-content">
          {error && <MessageStrip design="Negative">{error}</MessageStrip>}
          {loading && !bundle && <BusyIndicator active size="L" />}
          {bundle && (
            <>
              {activeNav === "overview" && (
                <OverviewPage data={bundle.overview} onRefresh={loadAll} />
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
