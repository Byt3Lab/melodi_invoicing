from __future__ import annotations

from core import get_prefix_table
from core.db.base_module_tables import BaseModuleTables

MODULE_NAME = "melodi_invoicing"
PREFIX_TABLE = get_prefix_table(MODULE_NAME)


class InvoicingTables(BaseModuleTables):
    """Tables SQL dynamiquement préfixées pour melodi_invoicing."""

    INVOICES = f"{PREFIX_TABLE}invoices"
    INVOICE_LINES = f"{PREFIX_TABLE}invoice_lines"


class InvoicingConfig:
    DEFAULT_LIMIT = 50
    MAX_LIMIT = 500
    DEFAULT_CURRENCY = "XAF"
    DEFAULT_SOURCE_MODULE = "melodi_invoicing"
    VALID_TYPES = ("customer_invoice", "supplier_bill", "credit_note")
    VALID_STATUSES = ("draft", "issued", "partially_paid", "paid", "cancelled")
