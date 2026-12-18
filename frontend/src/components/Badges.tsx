import { Tag } from "@ui5/webcomponents-react";
import type { CertificateType, OperatingMode, VerificationVerdict } from "../types/veritas";

export function OperatingModeBadge({ mode }: { mode: OperatingMode }) {
  const scheme =
    mode === "SAP_LIVE"
      ? "2"
      : mode === "SAP_SANDBOX"
        ? "6"
        : mode === "PUBLIC_DATASET"
          ? "1"
          : "7";
  return <Tag colorScheme={scheme}>MODE: {mode}</Tag>;
}

export function CertificateBadge({ cert }: { cert: CertificateType }) {
  const scheme =
    cert === "EXACT"
      ? "8"
      : cert === "CERTIFIED_LOWER_BOUND"
        ? "7"
        : cert === "FEASIBLE_UPPER_BOUND"
          ? "1"
          : "2";
  return <Tag colorScheme={scheme}>{cert}</Tag>;
}

export function VerdictBadge({ verdict }: { verdict: VerificationVerdict }) {
  const scheme =
    verdict === "PROCEED_LOW_RISK" || verdict === "PROCEED_WITH_APPROVAL"
      ? "8"
      : verdict === "REQUEST_INFORMATION" || verdict === "RECALCULATE"
        ? "1"
        : verdict === "ESCALATE_HUMAN"
          ? "5"
          : "2";
  return <Tag colorScheme={scheme}>{verdict}</Tag>;
}
