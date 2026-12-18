import type { ReactNode } from "react";
import {
  Breadcrumbs,
  BreadcrumbsItem,
  FlexBox,
  ObjectStatus,
  Title,
} from "@ui5/webcomponents-react";
import type { CertificateType, OperatingMode, VerificationVerdict } from "../types/veritas";

export function OperatingModeBadge({ mode }: { mode: OperatingMode }) {
  const state =
    mode === "SAP_LIVE"
      ? "Negative"
      : mode === "SAP_SANDBOX"
        ? "Information"
        : mode === "PUBLIC_DATASET"
          ? "Critical"
          : "Positive";
  return (
    <ObjectStatus state={state} showDefaultIcon>
      MODE: {mode}
    </ObjectStatus>
  );
}

export function CertificateBadge({ cert }: { cert: CertificateType }) {
  const state =
    cert === "EXACT"
      ? "Positive"
      : cert === "CERTIFIED_LOWER_BOUND"
        ? "Information"
        : cert === "FEASIBLE_UPPER_BOUND"
          ? "Critical"
          : "Negative";
  return (
    <ObjectStatus state={state} showDefaultIcon>
      {cert}
    </ObjectStatus>
  );
}

export function VerdictBadge({ verdict }: { verdict: VerificationVerdict }) {
  const state =
    verdict === "PROCEED_LOW_RISK" || verdict === "PROCEED_WITH_APPROVAL"
      ? "Positive"
      : verdict === "REQUEST_INFORMATION" || verdict === "RECALCULATE"
        ? "Critical"
        : verdict === "ESCALATE_HUMAN"
          ? "Information"
          : "Negative";
  return (
    <ObjectStatus state={state} showDefaultIcon>
      {verdict}
    </ObjectStatus>
  );
}

export interface HeaderAttr {
  label: string;
  value: string;
}

export function FioriObjectHeader({
  section,
  title,
  subtitle,
  mode,
  verdict,
  attributes,
  actions,
}: {
  section: string;
  title: string;
  subtitle: string;
  mode: OperatingMode;
  verdict?: VerificationVerdict;
  attributes?: HeaderAttr[];
  actions?: ReactNode;
}) {
  return (
    <div className="fiori-object-header">
      <Breadcrumbs>
        <BreadcrumbsItem>SAP S/4HANA Control Tower</BreadcrumbsItem>
        <BreadcrumbsItem>VeritasERP</BreadcrumbsItem>
        <BreadcrumbsItem>{section}</BreadcrumbsItem>
      </Breadcrumbs>

      <div className="fiori-header-row">
        <div>
          <Title level="H3">{title}</Title>
          <p className="muted">{subtitle}</p>
        </div>
        <FlexBox alignItems="Center" wrap="Wrap" style={{ gap: "0.75rem" }}>
          <OperatingModeBadge mode={mode} />
          {verdict && <VerdictBadge verdict={verdict} />}
          {actions}
        </FlexBox>
      </div>

      {attributes && attributes.length > 0 && (
        <div className="fiori-header-attrs">
          {attributes.map((attr) => (
            <div key={attr.label}>
              <span className="fiori-attr-label">{attr.label}</span>
              <span className="fiori-attr-value">{attr.value}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
