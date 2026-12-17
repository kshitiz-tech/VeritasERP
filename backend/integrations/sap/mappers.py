"""Mappers converting SAP S/4HANA OData V2/V4 payloads into VeritasERP domain models."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.core.exceptions import ProviderSchemaError
from backend.domain.common import (
    MoneyAmount,
    QuantityWithUnit,
    SourceProvenance,
    SourceSystemType,
    UncertaintyMetadata,
    utc_now,
)
from backend.domain.master_data import InventoryRecord, Material, Supplier
from backend.domain.operations import (
    BillOfMaterials,
    ProductionOrder,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesOrder,
)
from backend.integrations.sap.odata import hash_raw_payload

_SAP_DATE_RE = re.compile(r"^/Date\((-?\d+)(?:[+-]\d+)?\)/$")


def parse_sap_datetime(value: Any, *, default: datetime | None = None) -> datetime:
    """Parse OData V2 '/Date(ms)/' or ISO-8601 datetime strings into UTC datetime."""
    if value is None:
        if default is not None:
            return default
        raise ProviderSchemaError("Missing required SAP datetime field")
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    text = str(value).strip()
    match = _SAP_DATE_RE.match(text)
    if match:
        millis = int(match.group(1))
        return datetime.fromtimestamp(millis / 1000.0, tz=UTC)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError as exc:
        raise ProviderSchemaError(f"Unrecognized SAP datetime format: {text!r}") from exc


def _sap_provenance(
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
    raw: dict[str, Any],
) -> SourceProvenance:
    return SourceProvenance(
        source_type=source_type,
        system_id=system_id,
        endpoint=endpoint,
        retrieved_at=utc_now(),
        raw_record_hash=hash_raw_payload(raw),
        is_simulated=False,
    )


def map_business_partner_to_supplier(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> Supplier:
    """Map SAP API_BUSINESS_PARTNER A_BusinessPartner payload to Supplier."""
    bp_id = str(raw.get("BusinessPartner") or "").strip()
    if not bp_id:
        raise ProviderSchemaError("A_BusinessPartner missing BusinessPartner key")
    name = str(
        raw.get("BusinessPartnerFullName") or raw.get("OrganizationBPName1") or bp_id
    ).strip()
    country = str(raw.get("Country") or raw.get("CorrespondenceLanguage") or "DE").strip()[:64]
    if len(country) < 2:
        country = "DE"

    # Master BP endpoint omits operational SLA metrics; tag explicitly via completeness_score
    return Supplier(
        id=bp_id,
        name=name,
        country=country,
        reliability_score=0.95,
        base_lead_time_days=7.0,
        lead_time_std_days=0.0,
        switching_cost=MoneyAmount(amount=0.0, currency="USD"),
        min_order_quantity=0.0,
        max_capacity_units=10000.0,
        is_eligible=not bool(raw.get("IsMarkedForArchiving", False)),
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
        uncertainty=UncertaintyMetadata(
            completeness_score=0.4,
            is_imputed=True,
        ),
    )


def map_product_to_material(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> Material:
    """Map SAP API_PRODUCT_SRV A_Product payload to Material."""
    product_id = str(raw.get("Product") or "").strip()
    if not product_id:
        raise ProviderSchemaError("A_Product missing Product key")
    base_unit = str(raw.get("BaseUnit") or "EA").strip() or "EA"
    product_type = str(raw.get("ProductType") or "")
    name = str(raw.get("ProductDescription") or f"SAP Product {product_id}").strip()
    return Material(
        id=product_id,
        sku=product_id,
        name=name,
        base_unit=base_unit,
        standard_unit_cost=MoneyAmount(amount=0.0, currency="USD"),
        is_critical=(product_type in {"ROH", "HALB"}),
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
    )


def map_purchase_order(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> PurchaseOrder:
    """Map SAP OData V2 (API_PURCHASEORDER_PROCESS_SRV) or V4 (CE_PURCHASEORDER_0001) PO."""
    po_id = str(raw.get("PurchaseOrder") or "").strip()
    supplier_id = str(raw.get("Supplier") or "").strip()
    if not po_id or not supplier_id:
        raise ProviderSchemaError("PurchaseOrder missing PurchaseOrder or Supplier")
    currency = str(raw.get("DocumentCurrency") or "USD").strip().upper()
    if len(currency) != 3:
        currency = "USD"
    order_dt = parse_sap_datetime(
        raw.get("PurchaseOrderDate") or raw.get("CreationDate"),
        default=utc_now(),
    )

    # Extract expanded items from V2 (to_PurchaseOrderItem.results) or V4 (_PurchaseOrderItem)
    raw_items: list[dict[str, Any]] = []
    v2_expand = raw.get("to_PurchaseOrderItem")
    if isinstance(v2_expand, dict) and isinstance(v2_expand.get("results"), list):
        raw_items = [x for x in v2_expand["results"] if isinstance(x, dict)]
    elif isinstance(v2_expand, list):
        raw_items = [x for x in v2_expand if isinstance(x, dict)]
    elif isinstance(raw.get("_PurchaseOrderItem"), list):
        raw_items = [x for x in raw["_PurchaseOrderItem"] if isinstance(x, dict)]

    if not raw_items:
        raise ProviderSchemaError(f"PurchaseOrder {po_id} returned zero line items")

    mapped_items: list[PurchaseOrderItem] = []
    for idx, item in enumerate(raw_items, start=1):
        item_num = str(item.get("PurchaseOrderItem") or f"{idx * 10:05d}").strip()
        mat_id = str(item.get("Material") or item.get("Product") or "").strip()
        if not mat_id:
            raise ProviderSchemaError(f"PurchaseOrder {po_id} item {item_num} missing Material")
        qty = float(item.get("OrderQuantity") or 0.0)
        if qty <= 0.0:
            qty = 1.0
        unit = str(item.get("PurchaseOrderQuantityUnit") or item.get("OrderUnit") or "EA").strip()
        price = max(0.0, float(item.get("NetPriceAmount") or 0.0))
        expected_dt = parse_sap_datetime(
            item.get("ScheduleLineDeliveryDate") or raw.get("PurchaseOrderDate"),
            default=order_dt + timedelta(days=7),
        )
        mapped_items.append(
            PurchaseOrderItem(
                po_id=po_id,
                item_number=item_num,
                material_id=mat_id,
                quantity=QuantityWithUnit(value=qty, unit=unit),
                unit_price=MoneyAmount(amount=price, currency=currency),
                expected_delivery_date=expected_dt,
                status="OPEN",
                provenance=_sap_provenance(source_type, system_id, endpoint, item),
                uncertainty=UncertaintyMetadata(completeness_score=0.8),
            )
        )

    return PurchaseOrder(
        id=po_id,
        supplier_id=supplier_id,
        order_date=order_dt,
        currency=currency,
        status=str(raw.get("PurchasingProcessingStatus") or "OPEN").strip() or "OPEN",
        items=tuple(mapped_items),
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
    )


def map_material_stock(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> InventoryRecord:
    """Map SAP API_MATERIAL_STOCK_SRV A_MatlStkInAcctMod payload to InventoryRecord."""
    material_id = str(raw.get("Material") or "").strip()
    plant = str(raw.get("Plant") or "0001").strip()
    storage_loc = str(raw.get("StorageLocation") or "0001").strip()
    if not material_id:
        raise ProviderSchemaError("A_MatlStkInAcctMod missing Material key")
    wh_id = f"{plant}:{storage_loc}"
    qty = max(0.0, float(raw.get("MatlWrhsStkQtyInMatlBaseUnit") or 0.0))
    unit = str(raw.get("MaterialBaseUnit") or "EA").strip() or "EA"
    stock_type = str(raw.get("InventoryStockType") or "01").strip()
    rec_id = f"{material_id}@{wh_id}#{stock_type}"
    return InventoryRecord(
        id=rec_id,
        material_id=material_id,
        warehouse_id=wh_id,
        quantity_on_hand=QuantityWithUnit(value=qty, unit=unit),
        reserved_quantity=QuantityWithUnit(value=0.0, unit=unit),
        stock_type=stock_type,
        observed_at=utc_now(),
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
        uncertainty=UncertaintyMetadata(completeness_score=0.9),
    )


def map_sales_order(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> SalesOrder:
    """Map SAP API_SALES_ORDER_SRV / CE_SALESORDER_0001 payload to SalesOrder."""
    so_id = str(raw.get("SalesOrder") or "").strip()
    customer_id = str(raw.get("SoldToParty") or "").strip()
    if not so_id or not customer_id:
        raise ProviderSchemaError("SalesOrder missing SalesOrder or SoldToParty")
    currency = str(raw.get("TransactionCurrency") or "USD").strip().upper()
    if len(currency) != 3:
        currency = "USD"
    due_dt = parse_sap_datetime(
        raw.get("RequestedDeliveryDate"),
        default=utc_now() + timedelta(days=14),
    )

    raw_items: list[dict[str, Any]] = []
    v2_expand = raw.get("to_Item")
    if isinstance(v2_expand, dict) and isinstance(v2_expand.get("results"), list):
        raw_items = [x for x in v2_expand["results"] if isinstance(x, dict)]
    elif isinstance(raw.get("_Item"), list):
        raw_items = [x for x in raw["_Item"] if isinstance(x, dict)]
    first = raw_items[0] if raw_items else {}

    mat_id = str(first.get("Material") or raw.get("Material") or "UNKNOWN-MAT").strip()
    qty = max(1.0, float(first.get("RequestedQuantity") or 1.0))
    unit = str(first.get("RequestedQuantityUnit") or "EA").strip() or "EA"
    net_amount = max(0.0, float(first.get("NetAmount") or raw.get("TotalNetAmount") or 0.0))
    unit_rev = net_amount / qty if qty > 0 else 0.0

    return SalesOrder(
        id=so_id,
        customer_id=customer_id,
        material_id=mat_id,
        ordered_quantity=QuantityWithUnit(value=qty, unit=unit),
        unit_revenue=MoneyAmount(amount=round(unit_rev, 4), currency=currency),
        due_date=due_dt,
        late_penalty_per_day=MoneyAmount(amount=0.0, currency=currency),
        max_tolerable_delay_days=7.0,
        status=str(raw.get("OverallSDProcessStatus") or "OPEN").strip() or "OPEN",
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
    )


def map_production_order(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> ProductionOrder:
    """Map SAP API_PRODUCTION_ORDER_2_SRV payload to ProductionOrder."""
    order_id = str(raw.get("ManufacturingOrder") or "").strip()
    material_id = str(raw.get("Material") or "").strip()
    plant = str(raw.get("ProductionPlant") or raw.get("Plant") or "0001").strip()
    if not order_id or not material_id:
        raise ProviderSchemaError("ProductionOrder missing ManufacturingOrder or Material")
    qty = max(1.0, float(raw.get("TotalQuantity") or 1.0))
    unit = str(raw.get("ProductionUnit") or "EA").strip() or "EA"
    start_dt = parse_sap_datetime(raw.get("MfgOrderScheduledStartDate"), default=utc_now())
    end_dt = parse_sap_datetime(
        raw.get("MfgOrderScheduledEndDate"), default=start_dt + timedelta(days=5)
    )
    if start_dt > end_dt:
        end_dt = start_dt
    return ProductionOrder(
        id=order_id,
        facility_id=plant,
        material_id=material_id,
        target_quantity=QuantityWithUnit(value=qty, unit=unit),
        scheduled_start=start_dt,
        due_date=end_dt,
        status="RELEASED",
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
    )


def map_bill_of_material(
    raw: dict[str, Any],
    *,
    source_type: SourceSystemType,
    system_id: str,
    endpoint: str,
) -> BillOfMaterials:
    """Map SAP API_BILL_OF_MATERIAL_SRV component item to BillOfMaterials."""
    parent = str(raw.get("Material") or "").strip()
    component = str(raw.get("BillOfMaterialComponent") or "").strip()
    bom_id = str(raw.get("BillOfMaterial") or f"{parent}->{component}").strip()
    item_node = str(raw.get("BillOfMaterialItemNodeNumber") or "1").strip()
    if not parent or not component:
        raise ProviderSchemaError("BOM item missing Material or BillOfMaterialComponent")
    qty = max(0.0001, float(raw.get("BillOfMaterialItemQuantity") or 1.0))
    unit = str(raw.get("BillOfMaterialItemUnit") or "EA").strip() or "EA"
    return BillOfMaterials(
        id=f"{bom_id}:{item_node}",
        finished_material_id=parent,
        component_material_id=component,
        quantity_per_unit=qty,
        unit=unit,
        provenance=_sap_provenance(source_type, system_id, endpoint, raw),
    )
