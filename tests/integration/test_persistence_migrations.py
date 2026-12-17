"""Integration tests for Alembic migration round-trip and SQLAlchemy persistence."""

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from backend.persistence.base import build_engine, build_session_factory, session_scope
from backend.persistence.models import (
    AuditEventORM,
    MaterialORM,
    PurchaseOrderItemORM,
    PurchaseOrderORM,
    SupplierORM,
)
from backend.simulation.digital_twin import generate_synthetic_twin, load_twin_config
from sqlalchemy import inspect


@pytest.mark.integration
def test_alembic_upgrade_downgrade_and_orm_roundtrip(tmp_path: Path) -> None:
    db_url = os.environ.get("VERITAS_TEST_DATABASE_URL", "").strip()
    if not db_url:
        db_url = f"sqlite:///{tmp_path / 'test_veritas.db'}"

    alembic_ini = Path(__file__).resolve().parents[2] / "backend" / "persistence" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", db_url)

    # Verify clean upgrade -> downgrade -> upgrade round-trip
    command.upgrade(cfg, "head")
    engine = build_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    expected_tables = {
        "suppliers",
        "materials",
        "warehouses",
        "inventory_records",
        "customers",
        "production_facilities",
        "purchase_orders",
        "purchase_order_items",
        "bills_of_materials",
        "production_orders",
        "sales_orders",
        "shipments",
        "disruption_events",
        "decisions",
        "approval_requests",
        "audit_events",
    }
    assert expected_tables.issubset(tables)

    command.downgrade(cfg, "base")
    assert not expected_tables.intersection(set(inspect(engine).get_table_names()))

    command.upgrade(cfg, "head")

    # Persist twin records into migrated tables
    twin = generate_synthetic_twin(load_twin_config("small_v1"), seed=42).observable_state
    factory = build_session_factory(engine)
    with session_scope(factory) as session:
        sup = twin.suppliers[0]
        mat = twin.materials[0]
        po = twin.purchase_orders[0]
        item = po.items[0]

        session.add(
            SupplierORM(
                id=sup.id,
                name=sup.name,
                country=sup.country,
                reliability_score=sup.reliability_score,
                base_lead_time_days=sup.base_lead_time_days,
                lead_time_std_days=sup.lead_time_std_days,
                switching_cost_amount=sup.switching_cost.amount,
                currency=sup.switching_cost.currency,
                min_order_quantity=sup.min_order_quantity,
                max_capacity_units=sup.max_capacity_units,
                is_eligible=sup.is_eligible,
                provenance=sup.provenance.model_dump(mode="json"),
                uncertainty=sup.uncertainty.model_dump(mode="json"),
            )
        )
        session.add(
            MaterialORM(
                id=mat.id,
                sku=mat.sku,
                name=mat.name,
                base_unit=mat.base_unit,
                standard_unit_cost=mat.standard_unit_cost.amount,
                currency=mat.standard_unit_cost.currency,
                substitute_material_ids=list(mat.substitute_material_ids),
                is_critical=mat.is_critical,
                provenance=mat.provenance.model_dump(mode="json"),
            )
        )
        session.add(
            PurchaseOrderORM(
                id=po.id,
                supplier_id=po.supplier_id,
                order_date=po.order_date,
                currency=po.currency,
                status=po.status,
                payment_terms_days=po.payment_terms_days,
                provenance=po.provenance.model_dump(mode="json"),
            )
        )
        session.add(
            PurchaseOrderItemORM(
                po_id=po.id,
                item_number=item.item_number,
                material_id=item.material_id,
                quantity=item.quantity.value,
                unit=item.quantity.unit,
                unit_price=item.unit_price.amount,
                currency=item.unit_price.currency,
                expected_delivery_date=item.expected_delivery_date,
                confirmed_delivery_date=item.confirmed_delivery_date,
                status=item.status,
                provenance=item.provenance.model_dump(mode="json"),
                uncertainty=item.uncertainty.model_dump(mode="json"),
            )
        )
        session.add(
            AuditEventORM(
                id="AUD-MIG-1",
                sequence_number=1,
                event_type="TWIN_SEEDED",
                actor="pytest",
                operating_mode=twin.operating_mode.value,
                entity_type="PurchaseOrder",
                entity_id=po.id,
                payload={"seed": twin.seed},
                payload_hash="0123456789abcdef0123456789abcdef",
                prev_hash="GENESIS",
                timestamp=twin.generated_at,
            )
        )

    with session_scope(factory) as verify_session:
        loaded_po = verify_session.get(PurchaseOrderORM, twin.purchase_orders[0].id)
        assert loaded_po is not None
        assert loaded_po.supplier_id == twin.purchase_orders[0].supplier_id
        loaded_audit = verify_session.get(AuditEventORM, "AUD-MIG-1")
        assert loaded_audit is not None
        assert loaded_audit.payload["seed"] == 42

    engine.dispose()
