"""Unit tests for Digital Twin deterministic generation and leakage isolation."""

import pytest
from backend.integrations.sap.synthetic_provider import SyntheticERPProvider
from backend.simulation.digital_twin import (
    LatentGroundTruthState,
    ObservableERPState,
    generate_synthetic_twin,
    load_twin_config,
)


@pytest.mark.unit
@pytest.mark.parametrize("config_name", ["small_v1", "medium_v1", "large_v1"])
def test_digital_twin_reproducibility_across_scales(config_name: str) -> None:
    cfg = load_twin_config(config_name)
    run_a = generate_synthetic_twin(cfg, seed=42)
    run_b = generate_synthetic_twin(cfg, seed=42)
    run_diff = generate_synthetic_twin(cfg, seed=99)

    assert run_a.observable_state == run_b.observable_state
    assert run_a.latent_state == run_b.latent_state
    assert run_a.observable_state != run_diff.observable_state
    assert len(run_a.observable_state.suppliers) == cfg.num_suppliers
    assert len(run_a.observable_state.purchase_orders) == cfg.num_purchase_orders


@pytest.mark.unit
async def test_synthetic_provider_isolates_latent_ground_truth() -> None:
    cfg = load_twin_config("small_v1")
    bundle = generate_synthetic_twin(cfg, seed=7)

    provider = SyntheticERPProvider(bundle.observable_state)
    assert provider.capabilities.has_full_supply_graph is True

    # Verify provider holds only ObservableERPState and never exposes LatentGroundTruthState
    for attr_value in vars(provider).values():
        assert not isinstance(attr_value, LatentGroundTruthState)
    assert isinstance(provider._state, ObservableERPState)

    suppliers = await provider.get_suppliers(limit=10)
    assert len(suppliers) == cfg.num_suppliers
    assert all(s.provenance.is_simulated for s in suppliers)
