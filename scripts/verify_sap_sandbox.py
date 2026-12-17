"""Opt-in live SAP Business Accelerator Hub Sandbox smoke verification script."""

import asyncio
import sys

from backend.core.config import get_settings
from backend.core.exceptions import ProviderError
from backend.integrations.sap.sandbox_provider import SAPSandboxProvider


async def _run_smoke() -> int:
    settings = get_settings()
    api_key = settings.sap_sandbox_api_key
    if api_key is None or not api_key.get_secret_value().strip():
        print("SKIPPED: SAP_SANDBOX_API_KEY is not configured in environment/.env.")
        return 0

    provider = SAPSandboxProvider(settings=settings)
    try:
        suppliers = await provider.get_suppliers(limit=2)
        materials = await provider.get_materials(limit=2)
        print(f"Operating Mode: {provider.operating_mode}")
        print(f"Retrieved {len(suppliers)} suppliers, {len(materials)} materials from SAP Sandbox.")
        if suppliers:
            print(f"Sample Supplier Provenance: {suppliers[0].provenance.model_dump(mode='json')}")
        return 0
    except ProviderError as exc:
        print(f"SAP Sandbox error: {exc}", file=sys.stderr)
        return 1
    finally:
        await provider.aclose()


def main() -> int:
    """CLI entrypoint."""
    return asyncio.run(_run_smoke())


if __name__ == "__main__":
    raise SystemExit(main())
