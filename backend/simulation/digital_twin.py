"""Configurable synthetic ERP digital twin with strict observable vs. latent state separation."""

import json
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path

import numpy as np
from pydantic import Field

from backend.domain.common import (
    MoneyAmount,
    OperatingMode,
    QuantityWithUnit,
    SourceProvenance,
    SourceSystemType,
    UncertaintyMetadata,
    VeritasModel,
)
from backend.domain.decisions import DisruptionEvent, DisruptionType
from backend.domain.master_data import (
    Customer,
    InventoryRecord,
    Material,
    ProductionFacility,
    Supplier,
    Warehouse,
)
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesOrder,
    Shipment,
)

DEFAULT_SYNTHETIC_DIR = Path(__file__).resolve().parents[2] / "datasets" / "synthetic"


class TwinScale(StrEnum):
    """Supported synthetic enterprise scale tiers."""

    SMALL = "SMALL"
    MEDIUM = "MEDIUM"
    LARGE = "LARGE"


class TwinScenarioConfig(VeritasModel):
    """Versioned configuration schema for deterministic twin generation."""

    config_version: str = Field(min_length=1, max_length=64)
    scale: TwinScale
    reference_time: datetime
    num_suppliers: int = Field(ge=2)
    num_raw_materials: int = Field(ge=2)
    num_finished_goods: int = Field(ge=1)
    num_warehouses: int = Field(ge=1)
    num_facilities: int = Field(ge=1)
    num_customers: int = Field(ge=1)
    num_purchase_orders: int = Field(ge=1)
    num_production_orders: int = Field(ge=1)
    num_sales_orders: int = Field(ge=1)
    inventory_measurement_noise_std: float = Field(ge=0.0, le=0.5)
    missing_uncertainty_rate: float = Field(ge=0.0, le=0.9)


class ObservableERPState(VeritasModel):
    """Noisy/incomplete ERP state exposed to providers, optimizers, and agents."""

    config_version: str
    seed: int
    operating_mode: OperatingMode = OperatingMode.SYNTHETIC_TWIN
    generated_at: datetime
    suppliers: tuple[Supplier, ...]
    materials: tuple[Material, ...]
    warehouses: tuple[Warehouse, ...]
    inventory_records: tuple[InventoryRecord, ...]
    bills_of_materials: tuple[BillOfMaterials, ...]
    production_facilities: tuple[ProductionFacility, ...]
    production_orders: tuple[ProductionOrder, ...]
    purchase_orders: tuple[PurchaseOrder, ...]
    customers: tuple[Customer, ...]
    sales_orders: tuple[SalesOrder, ...]
    shipments: tuple[Shipment, ...]
    disruption_events: tuple[DisruptionEvent, ...] = ()


class LatentGroundTruthState(VeritasModel):
    """Hidden simulator ground truth restricted strictly to evaluation harnesses."""

    config_version: str
    seed: int
    true_inventory_by_record_id: dict[str, float]
    true_supplier_lead_times_days: dict[str, float]
    true_supplier_reliabilities: dict[str, float]
    true_disruption_delay_days: dict[str, float]
    true_demand_by_sales_order_id: dict[str, float]


class TwinGenerationResult(VeritasModel):
    """Paired observable and latent states produced by a single twin seed."""

    observable_state: ObservableERPState
    latent_state: LatentGroundTruthState


def load_twin_config(
    config_name: str = "small_v1",
    config_dir: Path = DEFAULT_SYNTHETIC_DIR,
) -> TwinScenarioConfig:
    """Load a versioned JSON scenario configuration."""
    path = config_dir / f"{config_name}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    return TwinScenarioConfig.model_validate(raw)


def _twin_provenance(
    config_version: str, reference_time: datetime, entity_tag: str
) -> SourceProvenance:
    return SourceProvenance(
        source_type=SourceSystemType.SYNTHETIC_TWIN,
        system_id=f"twin:{config_version}",
        endpoint=f"synthetic://{config_version}/{entity_tag}",
        retrieved_at=reference_time,
        is_simulated=True,
    )


def generate_synthetic_twin(
    config: TwinScenarioConfig,
    seed: int,
    *,
    inject_default_disruption: bool = True,
) -> TwinGenerationResult:
    """Deterministically construct paired ObservableERPState and LatentGroundTruthState."""
    rng = np.random.default_rng(seed)
    ref_time = config.reference_time

    # 1. Suppliers
    suppliers: list[Supplier] = []
    true_lead_times: dict[str, float] = {}
    true_reliabilities: dict[str, float] = {}
    countries = ("DE", "US", "JP", "MX", "CA", "NL")
    for idx in range(config.num_suppliers):
        sup_id = f"SUP-{idx + 1:03d}"
        true_lt = float(np.round(rng.uniform(3.0, 14.0), 2))
        lt_std = float(np.round(rng.uniform(0.5, 3.0), 2))
        true_rel = float(np.round(rng.uniform(0.75, 0.99), 3))
        obs_lt = max(1.0, float(np.round(true_lt + rng.normal(0.0, 0.5), 2)))
        obs_rel = float(np.clip(np.round(true_rel + rng.normal(0.0, 0.02), 3), 0.05, 1.0))
        moq = float(int(rng.integers(2, 10)) * 10)
        cap = float(moq + int(rng.integers(10, 40)) * 10)
        true_lead_times[sup_id] = true_lt
        true_reliabilities[sup_id] = true_rel
        suppliers.append(
            Supplier(
                id=sup_id,
                name=f"Synthetic Supplier {idx + 1:03d}",
                country=countries[idx % len(countries)],
                reliability_score=obs_rel,
                base_lead_time_days=obs_lt,
                lead_time_std_days=lt_std,
                switching_cost=MoneyAmount(
                    amount=float(int(rng.integers(5, 30)) * 100), currency="USD"
                ),
                min_order_quantity=moq,
                max_capacity_units=cap,
                is_eligible=True,
                provenance=_twin_provenance(config.config_version, ref_time, f"suppliers/{sup_id}"),
                uncertainty=UncertaintyMetadata(
                    std_error=lt_std,
                    lower_95=max(0.0, round(obs_lt - 1.96 * lt_std, 2)),
                    upper_95=round(obs_lt + 1.96 * lt_std, 2),
                    completeness_score=1.0,
                    distribution_family="normal_truncated",
                ),
            )
        )

    # 2. Raw materials and finished goods
    raw_materials: list[Material] = []
    for idx in range(config.num_raw_materials):
        mat_id = f"MAT-RAW-{idx + 1:03d}"
        raw_materials.append(
            Material(
                id=mat_id,
                sku=f"SKU-R-{idx + 1:04d}",
                name=f"Component Material {idx + 1:03d}",
                base_unit="EA",
                standard_unit_cost=MoneyAmount(
                    amount=float(np.round(rng.uniform(12.0, 120.0), 2)), currency="USD"
                ),
                substitute_material_ids=(),
                is_critical=(idx == 0),
                provenance=_twin_provenance(config.config_version, ref_time, f"materials/{mat_id}"),
            )
        )

    # Link simple substitute pairs among raw materials when >= 2
    if len(raw_materials) >= 2:
        raw_materials[0] = raw_materials[0].model_copy(
            update={"substitute_material_ids": (raw_materials[1].id,)}
        )

    finished_goods: list[Material] = []
    for idx in range(config.num_finished_goods):
        fg_id = f"MAT-FG-{idx + 1:03d}"
        finished_goods.append(
            Material(
                id=fg_id,
                sku=f"SKU-F-{idx + 1:04d}",
                name=f"Finished Assembly {idx + 1:03d}",
                base_unit="EA",
                standard_unit_cost=MoneyAmount(
                    amount=float(np.round(rng.uniform(250.0, 1200.0), 2)), currency="USD"
                ),
                substitute_material_ids=(),
                is_critical=True,
                provenance=_twin_provenance(config.config_version, ref_time, f"materials/{fg_id}"),
            )
        )
    all_materials = tuple(raw_materials + finished_goods)

    # 3. BOM links (each finished good requires 2 raw components)
    boms: list[BillOfMaterials] = []
    bom_idx = 1
    for fg_i, fg in enumerate(finished_goods):
        for offset in range(min(2, len(raw_materials))):
            comp = raw_materials[(fg_i + offset) % len(raw_materials)]
            bom_id = f"BOM-{bom_idx:03d}"
            boms.append(
                BillOfMaterials(
                    id=bom_id,
                    finished_material_id=fg.id,
                    component_material_id=comp.id,
                    quantity_per_unit=float(offset + 1),
                    unit="EA",
                    provenance=_twin_provenance(config.config_version, ref_time, f"boms/{bom_id}"),
                )
            )
            bom_idx += 1

    # 4. Warehouses & noisy InventoryRecords
    warehouses: list[Warehouse] = []
    for idx in range(config.num_warehouses):
        wh_id = f"WH-{idx + 1:03d}"
        warehouses.append(
            Warehouse(
                id=wh_id,
                name=f"Warehouse {idx + 1:03d}",
                location=f"Region-{(idx % 3) + 1}",
                capacity_units=float(int(rng.integers(5, 20)) * 500),
                holding_cost_per_unit_day=MoneyAmount(
                    amount=float(np.round(rng.uniform(0.05, 0.35), 3)), currency="USD"
                ),
                provenance=_twin_provenance(config.config_version, ref_time, f"warehouses/{wh_id}"),
            )
        )

    inventory_records: list[InventoryRecord] = []
    true_inventory: dict[str, float] = {}
    inv_idx = 1
    for mat in raw_materials:
        for wh in warehouses:
            rec_id = f"INV-{inv_idx:04d}"
            true_qty = float(int(rng.integers(40, 260)))
            noise = float(rng.normal(0.0, config.inventory_measurement_noise_std * true_qty))
            obs_qty = max(0.0, float(np.round(true_qty + noise, 1)))
            reserved = float(min(obs_qty, float(int(rng.integers(0, 25)))))
            missing_unc = bool(rng.random() < config.missing_uncertainty_rate)
            true_inventory[rec_id] = true_qty
            sigma_inv = round(config.inventory_measurement_noise_std * max(obs_qty, 1.0), 2)
            inventory_records.append(
                InventoryRecord(
                    id=rec_id,
                    material_id=mat.id,
                    warehouse_id=wh.id,
                    quantity_on_hand=QuantityWithUnit(value=obs_qty, unit="EA"),
                    reserved_quantity=QuantityWithUnit(value=reserved, unit="EA"),
                    stock_type="UNRESTRICTED",
                    observed_at=ref_time,
                    provenance=_twin_provenance(
                        config.config_version, ref_time, f"inventory/{rec_id}"
                    ),
                    uncertainty=UncertaintyMetadata(
                        std_error=None if missing_unc else sigma_inv,
                        lower_95=(
                            None if missing_unc else max(0.0, round(obs_qty - 1.96 * sigma_inv, 2))
                        ),
                        upper_95=None if missing_unc else round(obs_qty + 1.96 * sigma_inv, 2),
                        completeness_score=0.5 if missing_unc else 1.0,
                        is_imputed=missing_unc,
                    ),
                )
            )
            inv_idx += 1

    # 5. Facilities & Production Orders
    facilities: list[ProductionFacility] = []
    for idx in range(config.num_facilities):
        fac_id = f"PLANT-{idx + 1:03d}"
        facilities.append(
            ProductionFacility(
                id=fac_id,
                name=f"Manufacturing Plant {idx + 1:03d}",
                daily_capacity_units=float(int(rng.integers(10, 30)) * 20),
                changeover_cost=MoneyAmount(
                    amount=float(int(rng.integers(4, 15)) * 100), currency="USD"
                ),
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"facilities/{fac_id}"
                ),
            )
        )

    production_orders: list[ProductionOrder] = []
    for idx in range(config.num_production_orders):
        prod_id = f"PROD-{idx + 1:04d}"
        fac = facilities[idx % len(facilities)]
        fg = finished_goods[idx % len(finished_goods)]
        start_offset = int(rng.integers(1, 5))
        due_offset = start_offset + int(rng.integers(5, 12))
        production_orders.append(
            ProductionOrder(
                id=prod_id,
                facility_id=fac.id,
                material_id=fg.id,
                target_quantity=QuantityWithUnit(
                    value=float(int(rng.integers(5, 25)) * 10), unit="EA"
                ),
                scheduled_start=ref_time + timedelta(days=start_offset),
                due_date=ref_time + timedelta(days=due_offset),
                priority=int(rng.integers(1, 6)),
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"production/{prod_id}"
                ),
            )
        )

    # 6. Purchase Orders & Shipments
    purchase_orders: list[PurchaseOrder] = []
    shipments: list[Shipment] = []
    for idx in range(config.num_purchase_orders):
        po_id = f"PO-{4500001 + idx}"
        sup = suppliers[idx % len(suppliers)]
        mat = raw_materials[idx % len(raw_materials)]
        qty = float(max(sup.min_order_quantity, float(int(rng.integers(6, 25)) * 10)))
        qty = min(qty, sup.max_capacity_units)
        expected_dt = ref_time + timedelta(days=round(sup.base_lead_time_days))
        po_item = PurchaseOrderItem(
            po_id=po_id,
            item_number="00010",
            material_id=mat.id,
            quantity=QuantityWithUnit(value=qty, unit="EA"),
            unit_price=mat.standard_unit_cost,
            expected_delivery_date=expected_dt,
            confirmed_delivery_date=expected_dt,
            provenance=_twin_provenance(
                config.config_version, ref_time, f"purchase_orders/{po_id}/10"
            ),
        )
        purchase_orders.append(
            PurchaseOrder(
                id=po_id,
                supplier_id=sup.id,
                order_date=ref_time - timedelta(days=2),
                currency="USD",
                status="OPEN",
                items=(po_item,),
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"purchase_orders/{po_id}"
                ),
            )
        )
        ship_id = f"SHP-{idx + 1:04d}"
        shipments.append(
            Shipment(
                id=ship_id,
                reference_order_id=po_id,
                origin_id=sup.id,
                destination_id=warehouses[0].id,
                material_id=mat.id,
                quantity=QuantityWithUnit(value=qty, unit="EA"),
                transport_cost=MoneyAmount(
                    amount=float(np.round(qty * rng.uniform(1.5, 4.5), 2)), currency="USD"
                ),
                departure_at=ref_time - timedelta(days=1),
                estimated_arrival_at=expected_dt,
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"shipments/{ship_id}"
                ),
            )
        )

    # 7. Customers & Sales Orders
    customers: list[Customer] = []
    for idx in range(config.num_customers):
        cust_id = f"CUST-{idx + 1:03d}"
        tier = "STRATEGIC" if idx == 0 else "STANDARD"
        customers.append(
            Customer(
                id=cust_id,
                name=f"Customer {idx + 1:03d}",
                tier=tier,
                sla_penalty_multiplier=1.5 if tier == "STRATEGIC" else 1.0,
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"customers/{cust_id}"
                ),
            )
        )

    sales_orders: list[SalesOrder] = []
    true_demand: dict[str, float] = {}
    for idx in range(config.num_sales_orders):
        so_id = f"SO-{5000001 + idx}"
        cust = customers[idx % len(customers)]
        fg = finished_goods[idx % len(finished_goods)]
        obs_qty = float(int(rng.integers(4, 18)) * 10)
        true_demand[so_id] = float(max(10.0, round(obs_qty + rng.normal(0.0, 4.0), 1)))
        sales_orders.append(
            SalesOrder(
                id=so_id,
                customer_id=cust.id,
                material_id=fg.id,
                ordered_quantity=QuantityWithUnit(value=obs_qty, unit="EA"),
                unit_revenue=MoneyAmount(
                    amount=round(fg.standard_unit_cost.amount * 1.45, 2), currency="USD"
                ),
                due_date=ref_time + timedelta(days=int(rng.integers(9, 18))),
                late_penalty_per_day=MoneyAmount(
                    amount=round(400.0 * cust.sla_penalty_multiplier, 2), currency="USD"
                ),
                max_tolerable_delay_days=float(int(rng.integers(5, 10))),
                priority=1 if cust.tier == "STRATEGIC" else 3,
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"sales_orders/{so_id}"
                ),
            )
        )

    # 8. Optional initial disruption event with latent ground-truth delay
    disruptions: list[DisruptionEvent] = []
    true_disruption_delays: dict[str, float] = {}
    if inject_default_disruption and purchase_orders:
        disr_id = f"DISR-{seed}-001"
        obs_delay = float(np.round(rng.uniform(6.0, 12.0), 1))
        true_delay = float(max(1.0, np.round(obs_delay + rng.normal(0.0, 2.0), 1)))
        true_disruption_delays[disr_id] = true_delay
        disruptions.append(
            DisruptionEvent(
                id=disr_id,
                disruption_type=DisruptionType.SUPPLIER_DELAY,
                severity=0.75,
                affected_entity_type="PurchaseOrder",
                affected_entity_id=purchase_orders[0].id,
                estimated_delay_days=obs_delay,
                description=(
                    f"Carrier congestion delaying {purchase_orders[0].id} from "
                    f"{purchase_orders[0].supplier_id} by approximately {obs_delay} days."
                ),
                reported_at=ref_time,
                is_untrusted_text=True,
                provenance=_twin_provenance(
                    config.config_version, ref_time, f"disruptions/{disr_id}"
                ),
                uncertainty=UncertaintyMetadata(
                    std_error=2.0,
                    lower_95=max(0.0, round(obs_delay - 3.92, 2)),
                    upper_95=round(obs_delay + 3.92, 2),
                    completeness_score=1.0,
                    distribution_family="normal",
                ),
            )
        )

    observable = ObservableERPState(
        config_version=config.config_version,
        seed=seed,
        operating_mode=OperatingMode.SYNTHETIC_TWIN,
        generated_at=ref_time,
        suppliers=tuple(suppliers),
        materials=all_materials,
        warehouses=tuple(warehouses),
        inventory_records=tuple(inventory_records),
        bills_of_materials=tuple(boms),
        production_facilities=tuple(facilities),
        production_orders=tuple(production_orders),
        purchase_orders=tuple(purchase_orders),
        customers=tuple(customers),
        sales_orders=tuple(sales_orders),
        shipments=tuple(shipments),
        disruption_events=tuple(disruptions),
    )
    latent = LatentGroundTruthState(
        config_version=config.config_version,
        seed=seed,
        true_inventory_by_record_id=true_inventory,
        true_supplier_lead_times_days=true_lead_times,
        true_supplier_reliabilities=true_reliabilities,
        true_disruption_delay_days=true_disruption_delays,
        true_demand_by_sales_order_id=true_demand,
    )
    return TwinGenerationResult(observable_state=observable, latent_state=latent)
