"""Unit tests for all 19 VeritasERP domain entities, validation rules, and logging redaction."""

from datetime import UTC, datetime, timedelta

import pytest
from backend.core.logging import redact_sensitive_fields
from backend.domain import (
    ApprovalRequest,
    ApprovalStatus,
    AuditEvent,
    BillOfMaterials,
    BusinessAction,
    BusinessConstraint,
    CertificateType,
    Customer,
    Decision,
    DisruptionEvent,
    DisruptionType,
    FeasibilityStatus,
    InventoryRecord,
    Material,
    MoneyAmount,
    OperatingMode,
    ProductionFacility,
    ProductionOrder,
    PurchaseOrder,
    PurchaseOrderItem,
    QuantityWithUnit,
    RobustnessCertificate,
    SalesOrder,
    Shipment,
    SourceProvenance,
    SourceSystemType,
    Supplier,
    UncertaintyMetadata,
    VerificationVerdict,
    Warehouse,
)
from pydantic import ValidationError


def _prov(
    source: SourceSystemType = SourceSystemType.SYNTHETIC_TWIN, sim: bool = True
) -> SourceProvenance:
    return SourceProvenance(
        source_type=source,
        system_id="test-twin",
        endpoint="synthetic://unit-test",
        is_simulated=sim,
    )


@pytest.mark.unit
def test_all_19_domain_entities_construct_validly() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    prov = _prov()

    sup = Supplier(
        id="SUP-1",
        name="Primary Valves",
        country="DE",
        reliability_score=0.95,
        base_lead_time_days=5.0,
        lead_time_std_days=1.0,
        switching_cost=MoneyAmount(amount=500.0, currency="usd"),
        min_order_quantity=20.0,
        max_capacity_units=500.0,
        provenance=prov,
    )
    mat_raw = Material(
        id="MAT-1",
        sku="SKU-1",
        name="Valve Body",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=50.0, currency="USD"),
        provenance=prov,
    )
    mat_fg = Material(
        id="FG-1",
        sku="SKU-FG-1",
        name="Pump Assembly",
        base_unit="EA",
        standard_unit_cost=MoneyAmount(amount=400.0, currency="USD"),
        is_critical=True,
        provenance=prov,
    )
    wh = Warehouse(
        id="WH-1",
        name="Main Warehouse",
        location="Plant-North",
        capacity_units=5000.0,
        holding_cost_per_unit_day=MoneyAmount(amount=0.1, currency="USD"),
        provenance=prov,
    )
    inv = InventoryRecord(
        id="INV-1",
        material_id=mat_raw.id,
        warehouse_id=wh.id,
        quantity_on_hand=QuantityWithUnit(value=100.0, unit="ea"),
        reserved_quantity=QuantityWithUnit(value=25.0, unit="EA"),
        provenance=prov,
    )
    assert inv.unrestricted_available == 75.0

    po_item = PurchaseOrderItem(
        po_id="PO-1",
        item_number="00010",
        material_id=mat_raw.id,
        quantity=QuantityWithUnit(value=200.0, unit="EA"),
        unit_price=MoneyAmount(amount=50.0, currency="USD"),
        expected_delivery_date=now + timedelta(days=5),
        provenance=prov,
    )
    po = PurchaseOrder(
        id="PO-1",
        supplier_id=sup.id,
        order_date=now,
        currency="USD",
        items=(po_item,),
        provenance=prov,
    )
    assert po.total_amount == 10000.0

    bom = BillOfMaterials(
        id="BOM-1",
        finished_material_id=mat_fg.id,
        component_material_id=mat_raw.id,
        quantity_per_unit=2.0,
        unit="EA",
        provenance=prov,
    )
    fac = ProductionFacility(
        id="PLANT-1",
        name="Assembly Plant 1",
        daily_capacity_units=100.0,
        changeover_cost=MoneyAmount(amount=800.0, currency="USD"),
        provenance=prov,
    )
    prod = ProductionOrder(
        id="PROD-1",
        facility_id=fac.id,
        material_id=mat_fg.id,
        target_quantity=QuantityWithUnit(value=100.0, unit="EA"),
        scheduled_start=now + timedelta(days=1),
        due_date=now + timedelta(days=8),
        provenance=prov,
    )
    cust = Customer(id="CUST-1", name="Acme Industrial", provenance=prov)
    so = SalesOrder(
        id="SO-1",
        customer_id=cust.id,
        material_id=mat_fg.id,
        ordered_quantity=QuantityWithUnit(value=100.0, unit="EA"),
        unit_revenue=MoneyAmount(amount=600.0, currency="USD"),
        due_date=now + timedelta(days=10),
        late_penalty_per_day=MoneyAmount(amount=1000.0, currency="USD"),
        max_tolerable_delay_days=5.0,
        provenance=prov,
    )
    shp = Shipment(
        id="SHP-1",
        reference_order_id=po.id,
        origin_id=sup.id,
        destination_id=wh.id,
        material_id=mat_raw.id,
        quantity=QuantityWithUnit(value=200.0, unit="EA"),
        transport_cost=MoneyAmount(amount=400.0, currency="USD"),
        departure_at=now,
        estimated_arrival_at=now + timedelta(days=5),
        provenance=prov,
    )
    disr = DisruptionEvent(
        id="DISR-1",
        disruption_type=DisruptionType.SUPPLIER_DELAY,
        severity=0.8,
        affected_entity_type="PurchaseOrder",
        affected_entity_id=po.id,
        estimated_delay_days=9.0,
        description="Port delay",
        provenance=prov,
    )
    con = BusinessConstraint(
        id="CON-1",
        name="Hard SLA",
        constraint_type="DEADLINE",
        hard_limit=15.0,
        unit="DAYS",
        description="Max arrival day 15",
    )
    act = BusinessAction(
        id="ACT-1",
        action_type="EXPEDITE",
        title="Air freight expedite",
        target_entity_ids=(po.id,),
        estimated_cost=MoneyAmount(amount=12400.0, currency="USD"),
        provenance=prov,
    )
    cert = RobustnessCertificate(
        id="CERT-1",
        decision_id="DEC-1",
        certificate_type=CertificateType.EXACT,
        norm_type="standardized_l2",
        scaling_description="diagonal std scaling",
        radius_value=1.85,
        counterfactual_summary="If delay < 4.2 days, WAIT becomes optimal.",
        is_certified_lower_bound=True,
    )
    dec = Decision(
        id="DEC-1",
        disruption_id=disr.id,
        operating_mode=OperatingMode.SYNTHETIC_TWIN,
        selected_action_id=act.id,
        candidate_actions=(act,),
        optimal_cost=MoneyAmount(amount=12400.0, currency="USD"),
        optimality_status="GLOBALLY_OPTIMAL",
        verification_verdict=VerificationVerdict.PROCEED_WITH_APPROVAL,
        robustness_certificate=cert,
        provenance=prov,
    )
    app = ApprovalRequest(
        id="APP-1",
        decision_id=dec.id,
        required_role="PROCUREMENT_MANAGER",
        requested_by="veritas-agent",
        status=ApprovalStatus.APPROVED,
        rationale="Positive robustness margin",
        financial_exposure=MoneyAmount(amount=12400.0, currency="USD"),
        created_at=now,
        expires_at=now + timedelta(days=2),
        decided_by="human-operator",
        decided_at=now + timedelta(hours=1),
    )
    audit = AuditEvent(
        id="AUD-1",
        sequence_number=1,
        event_type="DECISION_CREATED",
        actor="veritas-agent",
        operating_mode=OperatingMode.SYNTHETIC_TWIN,
        entity_type="Decision",
        entity_id=dec.id,
        payload={"optimal_cost": 12400.0},
        payload_hash="abc123def4567890",
        prev_hash="GENESIS",
    )

    assert bom.quantity_per_unit == 2.0
    assert prod.id == "PROD-1"
    assert so.id == "SO-1"
    assert shp.id == "SHP-1"
    assert con.is_hard is True
    assert app.decided_by == "human-operator"
    assert audit.sequence_number == 1


@pytest.mark.unit
def test_domain_validation_rejects_invalid_invariants() -> None:
    prov = _prov()
    now = datetime(2026, 1, 1, tzinfo=UTC)

    # Synthetic provenance must never claim is_simulated=False
    with pytest.raises(ValidationError):
        SourceProvenance(
            source_type=SourceSystemType.SYNTHETIC_TWIN,
            system_id="twin",
            endpoint="synthetic://x",
            is_simulated=False,
        )

    # Invalid currency code
    with pytest.raises(ValidationError):
        MoneyAmount(amount=10.0, currency="US1")

    # Uncertainty interval inverted
    with pytest.raises(ValidationError):
        UncertaintyMetadata(lower_95=10.0, upper_95=5.0)

    # Reserved inventory > on_hand or unit mismatch
    with pytest.raises(ValidationError):
        InventoryRecord(
            id="INV-BAD",
            material_id="M1",
            warehouse_id="W1",
            quantity_on_hand=QuantityWithUnit(value=10.0, unit="EA"),
            reserved_quantity=QuantityWithUnit(value=15.0, unit="EA"),
            provenance=prov,
        )
    with pytest.raises(ValidationError):
        InventoryRecord(
            id="INV-UNIT",
            material_id="M1",
            warehouse_id="W1",
            quantity_on_hand=QuantityWithUnit(value=10.0, unit="EA"),
            reserved_quantity=QuantityWithUnit(value=5.0, unit="KG"),
            provenance=prov,
        )

    # Supplier max capacity < MOQ
    with pytest.raises(ValidationError):
        Supplier(
            id="SUP-BAD",
            name="Bad",
            country="US",
            reliability_score=0.9,
            base_lead_time_days=4.0,
            switching_cost=MoneyAmount(amount=100.0),
            min_order_quantity=100.0,
            max_capacity_units=50.0,
            provenance=prov,
        )

    # Self-referencing BOM
    with pytest.raises(ValidationError):
        BillOfMaterials(
            id="BOM-SELF",
            finished_material_id="M1",
            component_material_id="M1",
            quantity_per_unit=1.0,
            unit="EA",
            provenance=prov,
        )

    # ProductionOrder inverted schedule
    with pytest.raises(ValidationError):
        ProductionOrder(
            id="PROD-BAD",
            facility_id="F1",
            material_id="M1",
            target_quantity=QuantityWithUnit(value=10.0, unit="EA"),
            scheduled_start=now + timedelta(days=5),
            due_date=now,
            provenance=prov,
        )

    # Infeasible BusinessAction must state violated_constraints
    with pytest.raises(ValidationError):
        BusinessAction(
            id="ACT-BAD",
            action_type="SLOW_SHIP",
            title="Slow option",
            feasibility_status=FeasibilityStatus.INFEASIBLE,
            violated_constraints=(),
            provenance=prov,
        )

    # Heuristic estimate cannot claim certified lower bound (AGENTS.md 1.3)
    with pytest.raises(ValidationError):
        RobustnessCertificate(
            id="CERT-BAD",
            decision_id="DEC-1",
            certificate_type=CertificateType.HEURISTIC_ESTIMATE,
            norm_type="standardized_l2",
            scaling_description="diagonal",
            radius_value=1.0,
            counterfactual_summary="Heuristic only",
            is_certified_lower_bound=True,
        )


@pytest.mark.unit
def test_structured_logging_redacts_secrets() -> None:
    redacted = redact_sensitive_fields(
        None,
        "info",
        {
            "event": "sap_call",
            "APIKey": "my-secret-sap-key",
            "client_secret": "super-secret",
            "idempotency_key": "idem-12345",
        },
    )
    assert redacted["APIKey"] == "***REDACTED***"
    assert redacted["client_secret"] == "***REDACTED***"
    assert redacted["idempotency_key"] == "idem-12345"
