"""
modules/melodi_invoicing/models/invoice_model.py
================================================
Modèles autonomes de facturation (Factures & Lignes de facture).
- Fonctionne 100 % seul sans `melodi_contacts`, `melodi_product`, `melodi_currency` ni `melodi_taxation`.
- Zéro FK SQL physique inter-modules (`contact_id`, `branch_id`, `product_id`, `created_by` sont logiques).
- Traçabilité d'origine complète (`source_module`, `source_entity_type`, `source_entity_id`, `source_reference`, `source_url`, `metadata_json`)
  visible directement dans les tables SQL et l'interface admin.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, List, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, UniqueConstraint
from core.orm.model import (
    BaseModel,
    DateTime,
    Integer,
    Mapped,
    String,
    Text,
    mapped_column,
    relationship,
)
from modules.melodi_invoicing.config import InvoicingConfig, InvoicingTables


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _loads_json(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


class InvoiceModel(BaseModel):
    """Facture client, facture fournisseur ou avoir."""

    __tablename__ = InvoicingTables.INVOICES
    __table_args__ = (
        UniqueConstraint("invoice_number", name=f"uq_{InvoicingTables.INVOICES}_number"),
        CheckConstraint("total_ttc >= 0", name=f"ck_{InvoicingTables.INVOICES}_total_non_neg"),
        CheckConstraint("amount_paid >= 0", name=f"ck_{InvoicingTables.INVOICES}_paid_non_neg"),
        Index(f"ix_{InvoicingTables.INVOICES}_status_type", "status", "invoice_type"),
        Index(f"ix_{InvoicingTables.INVOICES}_contact_id", "contact_id"),
        Index(f"ix_{InvoicingTables.INVOICES}_branch_id", "branch_id"),
        Index(f"ix_{InvoicingTables.INVOICES}_source_module", "source_module"),
        Index(
            f"ix_{InvoicingTables.INVOICES}_source_entity",
            "source_module",
            "source_entity_type",
            "source_entity_id",
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(60), nullable=False)
    invoice_type: Mapped[str] = mapped_column(String(30), default="customer_invoice", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)

    # Snapshot partenaire autonome + identifiant logique optionnel vers melodi_contacts
    contact_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    partner_name: Mapped[str] = mapped_column(String(180), nullable=False)
    partner_email: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    partner_phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    partner_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    partner_tax_id: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # Identifiants logiques optionnels inter-modules
    branch_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    currency_code: Mapped[str] = mapped_column(String(3), default=InvoicingConfig.DEFAULT_CURRENCY, nullable=False)

    issue_date: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    due_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    subtotal_ht: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    total_ttc: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)

    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    terms: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Traçabilité d'origine inter-modules (ex: byt3lab_asso, byt3lab_suku, ou melodi_invoicing en manuel)
    source_module: Mapped[str] = mapped_column(
        String(80), default=InvoicingConfig.DEFAULT_SOURCE_MODULE, nullable=False
    )
    source_entity_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    source_entity_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, nullable=False
    )

    lines: Mapped[List["InvoiceLineModel"]] = relationship(
        "InvoiceLineModel",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineModel.position.asc()",
        lazy="selectin",
    )

    def to_dict(self, include_lines: bool = True) -> dict[str, Any]:
        data = {
            "id": self.id,
            "invoice_number": self.invoice_number,
            "invoice_type": self.invoice_type,
            "status": self.status,
            "contact_id": self.contact_id,
            "partner_name": self.partner_name,
            "partner_email": self.partner_email,
            "partner_phone": self.partner_phone,
            "partner_address": self.partner_address,
            "partner_tax_id": self.partner_tax_id,
            "branch_id": self.branch_id,
            "currency_code": self.currency_code,
            "issue_date": self.issue_date.isoformat() if self.issue_date else None,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "subtotal_ht": float(self.subtotal_ht),
            "discount_total": float(self.discount_total),
            "tax_total": float(self.tax_total),
            "total_ttc": float(self.total_ttc),
            "amount_paid": float(self.amount_paid),
            "amount_due": float(self.amount_due),
            "notes": self.notes,
            "terms": self.terms,
            "source_module": self.source_module,
            "source_entity_type": self.source_entity_type,
            "source_entity_id": self.source_entity_id,
            "source_reference": self.source_reference,
            "source_url": self.source_url,
            "metadata": _loads_json(self.metadata_json, {}),
            "created_by": self.created_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_lines:
            data["lines"] = [ln.to_dict() for ln in (self.lines or [])]
        return data


class InvoiceLineModel(BaseModel):
    """Ligne de facture (autonome + référence logique optionnelle `product_id`)."""

    __tablename__ = InvoicingTables.INVOICE_LINES
    __table_args__ = (
        CheckConstraint("quantity > 0", name=f"ck_{InvoicingTables.INVOICE_LINES}_qty_pos"),
        Index(f"ix_{InvoicingTables.INVOICE_LINES}_invoice_id", "invoice_id"),
        Index(f"ix_{InvoicingTables.INVOICE_LINES}_product_id", "product_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    invoice_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(
            f"{InvoicingTables.INVOICES}.id",
            name=f"fk_{InvoicingTables.INVOICE_LINES}_invoice_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    product_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    sku: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1.000"), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=Decimal("0.00"), nullable=False)
    tax_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0.0000"), nullable=False)

    line_subtotal_ht: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    line_tax_amount: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)
    line_total_ttc: Mapped[Decimal] = mapped_column(Numeric(15, 2), default=Decimal("0.00"), nullable=False)

    invoice: Mapped["InvoiceModel"] = relationship("InvoiceModel", back_populates="lines")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "invoice_id": self.invoice_id,
            "position": int(self.position),
            "product_id": self.product_id,
            "sku": self.sku,
            "description": self.description,
            "quantity": float(self.quantity),
            "unit_price": float(self.unit_price),
            "discount_percent": float(self.discount_percent),
            "tax_code": self.tax_code,
            "tax_rate": float(self.tax_rate),
            "line_subtotal_ht": float(self.line_subtotal_ht),
            "line_tax_amount": float(self.line_tax_amount),
            "line_total_ttc": float(self.line_total_ttc),
        }
