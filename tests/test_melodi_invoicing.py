import json
import os
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from core.module.module_manager import ModuleManager
from modules.melodi_invoicing.config import InvoicingTables, MODULE_NAME, PREFIX_TABLE
from modules.melodi_invoicing.models import InvoiceLineModel, InvoiceModel
from modules.melodi_invoicing.module import InvoicingModule
from modules.melodi_invoicing.services import (
    InvoicingService,
    InvoicingStateError,
    InvoicingValidationError,
    InvoicingVetoError,
)


class _InMemoryDB:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        self.session_factory = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def create_tables(self) -> None:
        tables = [InvoiceModel.__table__, InvoiceLineModel.__table__]
        async with self.engine.begin() as conn:
            await conn.run_sync(lambda sc: InvoiceModel.metadata.create_all(sc, tables=tables))

    @asynccontextmanager
    async def get_session(self):
        async with self.session_factory() as session:
            yield session

    async def close(self) -> None:
        await self.engine.dispose()


class TestMelodiInvoicingModule(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = _InMemoryDB()
        await self.db.create_tables()
        self.filters: dict[str, list] = {}
        self.events: list[tuple[str, dict]] = []

        self.app = MagicMock()
        self.app.db = self.db
        self.app.server = MagicMock()
        self.app.server.app = MagicMock()
        self.app.server.app.debug = False
        self.app.event_bus = None

        self.mod = InvoicingModule()
        self.mod.app = self.app
        self.mod.dirname = MODULE_NAME
        self.mod.t = lambda key, default=None, context=None: default or key

        async def _exec_filter(hook_name, payload=None):
            current = payload
            for fn in self.filters.get(hook_name, []):
                current = await fn(current)
            return current

        async def _notify_event(event_name, data=None):
            self.events.append((event_name, data))

        self.mod.execute_filter = _exec_filter
        self.mod.notify_event_listener = _notify_event
        self.service = InvoicingService(self.mod)
        self.mod.invoicing_service = self.service

    async def asyncTearDown(self):
        await self.db.close()

    def test_01_standalone_manifest_prefix_and_no_inter_module_fks(self):
        mm = ModuleManager.__new__(ModuleManager)
        self.assertTrue(mm.is_valid_module_name("melodi_invoicing"))
        self.assertTrue(PREFIX_TABLE.endswith("_"))
        self.assertTrue(InvoicingTables.INVOICES.startswith(PREFIX_TABLE))

        with open("modules/melodi_invoicing/infos.json", encoding="utf-8") as fh:
            info = json.load(fh)
        self.assertEqual(info["depends"], ["base"])

        own_tables = {InvoicingTables.INVOICES, InvoicingTables.INVOICE_LINES}
        for model in (InvoiceModel, InvoiceLineModel):
            for fk in model.__table__.foreign_keys:
                self.assertIn(fk.column.table.name, own_tables)

    async def test_02_module_load_rbac_nav_and_optional_integrations(self):
        mod = InvoicingModule()
        mod.app = self.app
        mod.api_router = MagicMock()
        mod.api_admin_router = MagicMock()
        mod.admin_router = MagicMock()
        mod.add_action = MagicMock()
        mod.register_navigation = MagicMock()
        mod.integration_with_module = AsyncMock()

        await mod.load()

        # 3 intégrations optionnelles (contacts, branches, product)
        self.assertEqual(mod.integration_with_module.await_count, 3)
        nav_kwargs = mod.register_navigation.call_args.kwargs
        self.assertEqual(nav_kwargs["required_permission"], "melodi_invoicing.invoicing:read")
        for child in nav_kwargs["children"]:
            self.assertEqual(child["required_permission"], "melodi_invoicing.invoicing:read")

        for lang in ("fr", "en"):
            self.assertTrue(os.path.exists(f"modules/melodi_invoicing/langs/{lang}/messages.json"))

    async def test_03_standalone_and_business_module_source_traceability(self):
        # 1. Facture créée de manière 100 % autonome par un admin
        manual = await self.service.create_invoice(
            {
                "partner_name": "Client Direct SARL",
                "currency_code": "XAF",
                "lines": [{"description": "Prestation conseil", "quantity": 2, "unit_price": 50000, "tax_rate": 19.25}],
            }
        )
        self.assertEqual(manual["source_module"], "melodi_invoicing")
        self.assertEqual(manual["subtotal_ht"], 100000.0)
        self.assertEqual(manual["tax_total"], 19250.0)
        self.assertEqual(manual["total_ttc"], 119250.0)

        # 2. Facture créée par byt3lab_asso (visible dans les tables melodi_invoicing avec son origine !)
        asso_inv = await self.mod.action_create_invoice(
            {
                "partner_name": "Amina Ndiaye",
                "currency_code": "XAF",
                "auto_issue": True,
                "lines": [{"description": "Cotisation Annuelle 2026", "quantity": 1, "unit_price": 25000, "tax_rate": 0}],
                "source_module": "byt3lab_asso",
                "source_entity_type": "membership_fee",
                "source_entity_id": "fee_42",
                "source_reference": "COT-2026-0042",
                "source_url": "/admin/byt3lab_asso/#/fees/42",
            }
        )
        self.assertEqual(asso_inv["status"], "issued")
        self.assertEqual(asso_inv["source_module"], "byt3lab_asso")
        self.assertEqual(asso_inv["source_reference"], "COT-2026-0042")

        # Filtrage par module origine
        only_asso = await self.service.list_invoices(source_module="byt3lab_asso")
        self.assertEqual(only_asso["total"], 1)
        self.assertEqual(only_asso["items"][0]["id"], asso_inv["id"])

        # Paiement partiel puis solde total
        p1 = await self.service.register_payment(asso_inv["id"], 10000, payment_reference="OM-001")
        self.assertEqual(p1["status"], "partially_paid")
        self.assertEqual(p1["amount_due"], 15000.0)

        p2 = await self.service.register_payment(asso_inv["id"], 15000, payment_reference="OM-002")
        self.assertEqual(p2["status"], "paid")
        self.assertEqual(p2["amount_due"], 0.0)

        # Impossible d'annuler une facture déjà payée
        with self.assertRaises(InvoicingStateError):
            await self.service.cancel_invoice(asso_inv["id"])

        with self.assertRaises(InvoicingValidationError):
            await self.service.create_invoice({"partner_name": "X", "lines": []})

    async def test_04_before_delete_virtual_fk_veto(self):
        draft = await self.service.create_invoice(
            {"partner_name": "Test Draft", "lines": [{"description": "Item", "quantity": 1, "unit_price": 1000}]}
        )

        async def veto_inv(payload):
            if payload["entity_id"] == draft["id"]:
                payload["allowed"] = False
                payload["reason"] = "Facture verrouillée par byt3lab_asso"
            return payload

        self.filters["invoice.before_delete"] = [veto_inv]
        with self.assertRaises(InvoicingVetoError):
            await self.service.delete_invoice(draft["id"])

        self.filters.clear()
        deleted = await self.service.delete_invoice(draft["id"])
        self.assertTrue(deleted["deleted"])


if __name__ == "__main__":
    unittest.main()
