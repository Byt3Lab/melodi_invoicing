from __future__ import annotations

from typing import Any

from core.module import ApplicationModule, Permission
from modules.melodi_invoicing.config import InvoicingTables
from modules.melodi_invoicing.controllers.api import InvoicingAPIController
from modules.melodi_invoicing.controllers.web import InvoicingWebController
from modules.melodi_invoicing.services import InvoicingService


class InvoicingModule(ApplicationModule):
    """Module de base autonome de facturation MELODI."""

    def __init__(self) -> None:
        super().__init__(name="melodi_invoicing", router_name="melodi_invoicing")
        self.invoicing_service: InvoicingService | None = None

    def _get_permissions(self) -> list[Permission]:
        return [
            Permission(self, "invoicing:read", description="Consulter les factures, avoirs et statistiques de facturation"),
            Permission(self, "invoicing:write", description="Créer, émettre, encaisser, annuler et supprimer des factures"),
        ]

    async def run_dev_migrations(self) -> None:
        from modules.melodi_invoicing.models import InvoiceLineModel, InvoiceModel

        await self.app.db.create_all([InvoiceModel, InvoiceLineModel])

    def _register_actions(self) -> None:
        self.add_action("invoicing.list", self.action_list_invoices)
        self.add_action("invoicing.get", self.action_get_invoice)
        self.add_action("invoicing.create", self.action_create_invoice)
        self.add_action("invoicing.issue", self.action_issue_invoice)
        self.add_action("invoicing.register_payment", self.action_register_payment)
        self.add_action("invoicing.cancel", self.action_cancel_invoice)
        self.add_action("invoicing.delete", self.action_delete_invoice)
        self.add_action("invoicing.stats", self.action_stats)
        # Alias rétrocompatibles
        self.add_action("create_invoice", self.action_create_invoice)
        self.add_action("get_invoice", self.action_get_invoice)

    def _register_routes(self) -> None:
        for router in (self.api_router, self.api_admin_router):
            router.add_route("/stats", InvoicingAPIController.stats, methods=["GET"])
            router.add_route("/invoices", InvoicingAPIController.list_invoices, methods=["GET"])
            router.add_route("/invoices", InvoicingAPIController.create_invoice, methods=["POST"])
            # Routes d'actions fixes (§8.1 — pas de segment imbriqué /<id>/action)
            router.add_route("/invoices/issue", InvoicingAPIController.issue_invoice, methods=["POST"])
            router.add_route("/invoices/pay", InvoicingAPIController.register_payment, methods=["POST"])
            router.add_route("/invoices/cancel", InvoicingAPIController.cancel_invoice, methods=["POST"])
            router.add_route("/invoices/<invoice_id>", InvoicingAPIController.get_invoice, methods=["GET"])
            router.add_route("/invoices/<invoice_id>", InvoicingAPIController.delete_invoice, methods=["DELETE"])

        self.admin_router.add_route("", InvoicingWebController.index, methods=["GET"])
        self.admin_router.add_route("/", InvoicingWebController.index, methods=["GET"])

    def _register_navigation(self) -> None:
        perm_read = "melodi_invoicing.invoicing:read"
        self.register_navigation(
            id="melodi_invoicing_root",
            label="Facturation",
            icon="name=receipt_long&fill=white",
            url="/admin/melodi_invoicing/#/all",
            priority=42,
            required_permission=perm_read,
            children=[
                {
                    "id": "melodi_invoicing_all",
                    "label": "Toutes les factures",
                    "icon": "name=description&fill=white",
                    "url": "/admin/melodi_invoicing/#/all",
                    "required_permission": perm_read,
                },
                {
                    "id": "melodi_invoicing_draft",
                    "label": "Brouillons",
                    "icon": "name=edit_note&fill=white",
                    "url": "/admin/melodi_invoicing/#/draft",
                    "required_permission": perm_read,
                },
                {
                    "id": "melodi_invoicing_issued",
                    "label": "Émises / En attente",
                    "icon": "name=schedule&fill=white",
                    "url": "/admin/melodi_invoicing/#/issued",
                    "required_permission": perm_read,
                },
                {
                    "id": "melodi_invoicing_paid",
                    "label": "Payées",
                    "icon": "name=check_circle&fill=white",
                    "url": "/admin/melodi_invoicing/#/paid",
                    "required_permission": perm_read,
                },
            ],
        )

    async def _integrate_with_contacts(self) -> None:
        await self.register_virtual_fk(
            target_module="melodi_contacts",
            hook_name="contact.before_delete",
            source_table=InvoicingTables.INVOICES,
            source_column="contact_id",
            target_table="ml_melodi_contacts_contacts",
            target_column="id",
            on_delete="RESTRICT",
            description="Empêche la suppression d'un contact possédant des factures.",
        )

    async def _integrate_with_branches(self) -> None:
        await self.register_virtual_fk(
            target_module="melodi_branches",
            hook_name="branch.before_delete",
            source_table=InvoicingTables.INVOICES,
            source_column="branch_id",
            target_table="ml_melodi_branches_branches",
            target_column="id",
            on_delete="SET_NULL",
            description="Détache branch_id sur les factures si l'agence est supprimée.",
        )

    async def _integrate_with_product(self) -> None:
        await self.register_virtual_fk(
            target_module="melodi_product",
            hook_name="product.before_delete",
            source_table=InvoicingTables.INVOICE_LINES,
            source_column="product_id",
            target_table="ml_product_products",
            target_column="id",
            on_delete="SET_NULL",
            description="Détache product_id sur les lignes de facture si un produit est supprimé.",
        )

    async def load(self) -> None:
        self.permissions = self._get_permissions()
        self.invoicing_service = InvoicingService(self)

        if getattr(getattr(self.app, "server", None), "app", None) and self.app.server.app.debug:
            await self.run_dev_migrations()

        self._register_actions()
        self._register_routes()
        self._register_navigation()

        # Intégrations 100 % optionnelles (melodi_invoicing fonctionne parfaitement seul!)
        await self.integration_with_module("melodi_contacts", self._integrate_with_contacts)
        await self.integration_with_module("melodi_branches", self._integrate_with_branches)
        await self.integration_with_module("melodi_product", self._integrate_with_product)

    # ─── Handlers d'Actions Inter-Modules ──────────────────────────────────────

    async def action_list_invoices(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.list_invoices(
            search=p.get("search"),
            status=p.get("status"),
            invoice_type=p.get("invoice_type"),
            contact_id=p.get("contact_id"),
            branch_id=p.get("branch_id"),
            source_module=p.get("source_module"),
            source_entity_type=p.get("source_entity_type"),
            source_entity_id=p.get("source_entity_id"),
            limit=p.get("limit"),
            offset=p.get("offset"),
        )

    async def action_get_invoice(self, payload: dict[str, Any] | str | None = None) -> dict[str, Any] | None:
        iid = payload.get("invoice_id") or payload.get("id") if isinstance(payload, dict) else payload
        if not iid:
            return None
        assert self.invoicing_service is not None
        try:
            return await self.invoicing_service.get_invoice(str(iid))
        except Exception:
            return None

    async def action_create_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        assert self.invoicing_service is not None
        return await self.invoicing_service.create_invoice(payload or {})

    async def action_issue_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.issue_invoice(str(p.get("invoice_id") or p.get("id") or ""))

    async def action_register_payment(self, payload: dict[str, Any]) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.register_payment(
            str(p.get("invoice_id") or p.get("id") or ""),
            p.get("amount", 0),
            payment_reference=p.get("payment_reference"),
        )

    async def action_cancel_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.cancel_invoice(str(p.get("invoice_id") or p.get("id") or ""))

    async def action_delete_invoice(self, payload: dict[str, Any]) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.delete_invoice(str(p.get("invoice_id") or p.get("id") or ""))

    async def action_stats(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        p = payload or {}
        assert self.invoicing_service is not None
        return await self.invoicing_service.get_stats(source_module=p.get("source_module"))


module = InvoicingModule()
