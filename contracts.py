from __future__ import annotations

from typing import Any, List, Optional, TypedDict


class InvoiceLineInput(TypedDict, total=False):
    product_id: str
    sku: str
    description: str
    quantity: float | str
    unit_price: float | str
    discount_percent: float | str
    tax_code: str
    tax_rate: float | str


class CreateInvoicePayload(TypedDict, total=False):
    invoice_type: str
    invoice_number: str
    contact_id: str
    partner_name: str
    partner_email: str
    partner_phone: str
    partner_address: str
    partner_tax_id: str
    branch_id: str
    currency_code: str
    issue_date: str
    due_date: str
    notes: str
    terms: str
    auto_issue: bool
    lines: List[InvoiceLineInput]
    source_module: str
    source_entity_type: str
    source_entity_id: str
    source_reference: str
    source_url: str
    metadata: dict[str, Any]


class RegisterPaymentPayload(TypedDict, total=False):
    invoice_id: str
    amount: float | str
    payment_reference: str
    source_module: str
