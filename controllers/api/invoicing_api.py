from __future__ import annotations

from typing import Any

from core.routing import Request, Response
from core.routing.decorator import require_permission
from modules.melodi_invoicing.config import InvoicingConfig
from modules.melodi_invoicing.services import InvoicingError, InvoicingService


class InvoicingAPIController:
    """Contrôleur API REST JSON autonome pour `melodi_invoicing`."""

    @staticmethod
    def _get_service(request: Request) -> InvoicingService:
        module = getattr(request, "module", None) or request.app.module_manager.modules.get("melodi_invoicing")
        if module and getattr(module, "invoicing_service", None):
            return module.invoicing_service
        return InvoicingService(module)

    @staticmethod
    async def _read_json(request: Request) -> dict[str, Any]:
        if hasattr(request, "get_json"):
            data = request.get_json()
            if hasattr(data, "__await__"):
                data = await data
            return data if isinstance(data, dict) else {}
        data = getattr(request, "json", None)
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _query(request: Request) -> dict[str, Any]:
        return getattr(request, "args", None) or getattr(request, "query", None) or {}

    @staticmethod
    def _parse_pagination(q: dict[str, Any]) -> tuple[int, int]:
        try:
            limit = int(q.get("limit", InvoicingConfig.DEFAULT_LIMIT))
        except (TypeError, ValueError):
            limit = InvoicingConfig.DEFAULT_LIMIT
        try:
            offset = int(q.get("offset", 0))
        except (TypeError, ValueError):
            offset = 0
        return limit, offset

    @staticmethod
    def _error_response(response: Response, exc: Exception):
        if isinstance(exc, InvoicingError):
            return response.render_json(
                {"success": False, "error": {"code": exc.code, "message": exc.message, "details": exc.details}},
                status_code=exc.status_code,
            )
        return response.render_json(
            {"success": False, "error": {"code": "INTERNAL_ERROR", "message": str(exc)}},
            status_code=500,
        )

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:read")
    async def stats(request: Request, response: Response):
        try:
            q = InvoicingAPIController._query(request)
            data = await InvoicingAPIController._get_service(request).get_stats(
                source_module=q.get("source_module") or None
            )
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:read")
    async def list_invoices(request: Request, response: Response):
        try:
            q = InvoicingAPIController._query(request)
            limit, offset = InvoicingAPIController._parse_pagination(q)
            res = await InvoicingAPIController._get_service(request).list_invoices(
                search=q.get("search") or q.get("q") or None,
                status=q.get("status") or None,
                invoice_type=q.get("invoice_type") or None,
                contact_id=q.get("contact_id") or None,
                branch_id=q.get("branch_id") or None,
                source_module=q.get("source_module") or None,
                source_entity_type=q.get("source_entity_type") or None,
                source_entity_id=q.get("source_entity_id") or None,
                limit=limit,
                offset=offset,
            )
            return response.render_json(
                {"success": True, "data": res["items"], "meta": {"total": res["total"], "limit": limit, "offset": offset}}
            )
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:read")
    async def get_invoice(request: Request, response: Response):
        try:
            iid = request.params.get("invoice_id") or InvoicingAPIController._query(request).get("id")
            data = await InvoicingAPIController._get_service(request).get_invoice(str(iid or ""))
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:write")
    async def create_invoice(request: Request, response: Response):
        try:
            body = await InvoicingAPIController._read_json(request)
            user = getattr(request, "user", None)
            uid = getattr(user, "id", None) if user is not None and not isinstance(user, dict) else (user or {}).get("id")
            data = await InvoicingAPIController._get_service(request).create_invoice(
                body, created_by=str(uid) if uid else None
            )
            return response.render_json({"success": True, "data": data}, status_code=201)
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:write")
    async def issue_invoice(request: Request, response: Response):
        try:
            body = await InvoicingAPIController._read_json(request)
            q = InvoicingAPIController._query(request)
            iid = body.get("invoice_id") or body.get("id") or q.get("id")
            data = await InvoicingAPIController._get_service(request).issue_invoice(str(iid or ""))
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:write")
    async def register_payment(request: Request, response: Response):
        try:
            body = await InvoicingAPIController._read_json(request)
            q = InvoicingAPIController._query(request)
            iid = body.get("invoice_id") or body.get("id") or q.get("id")
            data = await InvoicingAPIController._get_service(request).register_payment(
                str(iid or ""),
                body.get("amount", 0),
                payment_reference=body.get("payment_reference"),
            )
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:write")
    async def cancel_invoice(request: Request, response: Response):
        try:
            body = await InvoicingAPIController._read_json(request)
            q = InvoicingAPIController._query(request)
            iid = body.get("invoice_id") or body.get("id") or q.get("id")
            data = await InvoicingAPIController._get_service(request).cancel_invoice(str(iid or ""))
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:write")
    async def delete_invoice(request: Request, response: Response):
        try:
            q = InvoicingAPIController._query(request)
            iid = request.params.get("invoice_id") or q.get("id")
            data = await InvoicingAPIController._get_service(request).delete_invoice(str(iid or ""))
            return response.render_json({"success": True, "data": data})
        except Exception as exc:
            return InvoicingAPIController._error_response(response, exc)
