"""
modules/melodi_invoicing/services/invoicing_service.py
======================================================
Service métier 100 % autonome de facturation MELODI.
- Calcul exact (`Decimal`) des lignes (remise, HT, taxe, TTC) et totaux facture.
- Machine à états stricte : draft → issued → partially_paid → paid | cancelled.
- Suppression atomique avec `invoice.before_delete` (uniquement sur draft/cancelled).
- Événements post-commit : `invoice.created`, `invoice.issued`, `invoice.partially_paid`,
  `invoice.paid`, `invoice.cancelled`, `invoice.deleted` (consommables par `melodi_accounting`,
  `melodi_notifications`, `byt3lab_asso`, `byt3lab_suku` sans couplage!).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from modules.melodi_invoicing.config import InvoicingConfig
from modules.melodi_invoicing.repositories.invoicing_repository import InvoicingRepository


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class InvoicingError(Exception):
    status_code = 400
    code = "INVOICING_ERROR"

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}


class InvoicingValidationError(InvoicingError):
    status_code = 400
    code = "VALIDATION_FAILED"


class InvoicingNotFoundError(InvoicingError):
    status_code = 404
    code = "NOT_FOUND"


class InvoicingStateError(InvoicingError):
    status_code = 409
    code = "INVALID_STATE_TRANSITION"


class InvoicingVetoError(InvoicingError):
    status_code = 409
    code = "DELETE_RESTRICTED"


class InvoicingService:
    def __init__(self, module: Any) -> None:
        self.module = module
        self.repo = InvoicingRepository(module)

    async def _emit_event(self, event_name: str, payload: dict[str, Any]) -> None:
        try:
            await self.module.notify_event_listener(event_name, payload)
        except Exception:
            pass
        event_bus = getattr(getattr(self.module, "app", None), "event_bus", None)
        if event_bus and hasattr(event_bus, "publish"):
            try:
                await event_bus.publish(self.module.dirname, event_name, payload)
            except Exception:
                pass

    async def _run_before_delete(self, entity: Any, invoice_id: str, session: Any) -> None:
        payload = {
            "entity": entity,
            "entity_id": invoice_id,
            "session": session,
            "allowed": True,
            "reason": None,
        }
        result = await self.module.execute_filter("invoice.before_delete", payload)
        if isinstance(result, dict) and result.get("allowed", True) is False:
            raise InvoicingVetoError(
                result.get("reason")
                or "Suppression refusée : cette facture est référencée par un autre module."
            )

    def _dec(self, value: Any, default: str = "0") -> Decimal:
        try:
            return Decimal(str(default if value in (None, "") else value))
        except (InvalidOperation, TypeError, ValueError):
            raise InvoicingValidationError(f"Montant ou quantité invalide : {value}")

    def _parse_date(self, value: Any, default: datetime | None = None) -> datetime | None:
        if value in (None, ""):
            return default
        if isinstance(value, datetime):
            return value.replace(tzinfo=None)
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            raise InvoicingValidationError(f"Format de date ISO invalide : {value}")

    async def _generate_number(self, invoice_type: str) -> str:
        prefix_map = {
            "customer_invoice": "FAC",
            "supplier_bill": "ACH",
            "credit_note": "AVO",
        }
        year = _utcnow().year
        prefix = f"{prefix_map.get(invoice_type, 'FAC')}-{year}-"
        count = await self.repo.count_by_prefix(prefix)
        return f"{prefix}{count + 1:05d}"

    async def get_stats(self, *, source_module: str | None = None) -> dict[str, Any]:
        return await self.repo.get_stats(source_module=source_module)

    async def list_invoices(self, **kwargs: Any) -> dict[str, Any]:
        items, total = await self.repo.list_invoices(**kwargs)
        return {"items": [inv.to_dict(include_lines=False) for inv in items], "total": total}

    async def get_invoice(self, invoice_id: str) -> dict[str, Any]:
        iid = str(invoice_id or "").strip()
        if not iid:
            raise InvoicingValidationError("invoice_id requis.")
        obj = await self.repo.get_invoice(iid)
        if not obj:
            raise InvoicingNotFoundError(f"Facture introuvable : {iid}")
        return obj.to_dict(include_lines=True)

    async def create_invoice(self, payload: dict[str, Any], *, created_by: str | None = None) -> dict[str, Any]:
        invoice_type = str(payload.get("invoice_type") or "customer_invoice").strip().lower()
        if invoice_type not in InvoicingConfig.VALID_TYPES:
            raise InvoicingValidationError(f"invoice_type invalide ({InvoicingConfig.VALID_TYPES}).")

        partner_name = str(payload.get("partner_name") or "").strip()
        if not partner_name:
            raise InvoicingValidationError("partner_name est requis.", details={"partner_name": ["Champ requis"]})

        raw_lines = payload.get("lines") or []
        if not isinstance(raw_lines, list) or len(raw_lines) == 0:
            raise InvoicingValidationError("Au moins une ligne de facture est requise.", details={"lines": ["Liste vide"]})

        computed_lines: list[dict[str, Any]] = []
        subtotal_ht = Decimal("0.00")
        discount_total = Decimal("0.00")
        tax_total = Decimal("0.00")

        for idx, raw in enumerate(raw_lines, start=1):
            desc = str(raw.get("description") or "").strip()
            if not desc:
                raise InvoicingValidationError(f"Description manquante sur la ligne #{idx}.")
            qty = self._dec(raw.get("quantity"), "1")
            unit_price = self._dec(raw.get("unit_price"), "0")
            disc_pct = self._dec(raw.get("discount_percent"), "0")
            tax_rate = self._dec(raw.get("tax_rate"), "0")

            if qty <= 0:
                raise InvoicingValidationError(f"Quantité invalide sur la ligne #{idx}.")
            if unit_price < 0 or disc_pct < 0 or disc_pct > 100 or tax_rate < 0:
                raise InvoicingValidationError(f"Valeurs tarifaires invalides sur la ligne #{idx}.")

            gross = (qty * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            disc_amt = (gross * disc_pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            net_ht = (gross - disc_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_tax = (net_ht * tax_rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line_ttc = (net_ht + line_tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            subtotal_ht += net_ht
            discount_total += disc_amt
            tax_total += line_tax

            computed_lines.append(
                {
                    "position": idx,
                    "product_id": str(raw.get("product_id") or "").strip() or None,
                    "sku": str(raw.get("sku") or "").strip() or None,
                    "description": desc,
                    "quantity": qty.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP),
                    "unit_price": unit_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "discount_percent": disc_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "tax_code": str(raw.get("tax_code") or "").strip().upper() or None,
                    "tax_rate": tax_rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
                    "line_subtotal_ht": net_ht,
                    "line_tax_amount": line_tax,
                    "line_total_ttc": line_ttc,
                }
            )

        total_ttc = (subtotal_ht + tax_total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        invoice_number = str(payload.get("invoice_number") or "").strip().upper() or await self._generate_number(invoice_type)
        auto_issue = bool(payload.get("auto_issue", False))
        status = "issued" if auto_issue else "draft"
        metadata = payload.get("metadata")

        invoice_data = {
            "id": f"inv_{uuid.uuid4().hex[:12]}",
            "invoice_number": invoice_number,
            "invoice_type": invoice_type,
            "status": status,
            "contact_id": str(payload.get("contact_id") or "").strip() or None,
            "partner_name": partner_name,
            "partner_email": str(payload.get("partner_email") or "").strip().lower() or None,
            "partner_phone": str(payload.get("partner_phone") or "").strip() or None,
            "partner_address": str(payload.get("partner_address") or "").strip() or None,
            "partner_tax_id": str(payload.get("partner_tax_id") or "").strip() or None,
            "branch_id": str(payload.get("branch_id") or "").strip() or None,
            "currency_code": str(payload.get("currency_code") or InvoicingConfig.DEFAULT_CURRENCY).strip().upper(),
            "issue_date": self._parse_date(payload.get("issue_date"), default=_utcnow()),
            "due_date": self._parse_date(payload.get("due_date"), default=None),
            "subtotal_ht": subtotal_ht,
            "discount_total": discount_total,
            "tax_total": tax_total,
            "total_ttc": total_ttc,
            "amount_paid": Decimal("0.00"),
            "amount_due": total_ttc,
            "notes": str(payload.get("notes") or "").strip() or None,
            "terms": str(payload.get("terms") or "").strip() or None,
            "source_module": str(payload.get("source_module") or InvoicingConfig.DEFAULT_SOURCE_MODULE).strip(),
            "source_entity_type": str(payload.get("source_entity_type") or "").strip() or None,
            "source_entity_id": str(payload.get("source_entity_id") or "").strip() or None,
            "source_reference": str(payload.get("source_reference") or "").strip() or None,
            "source_url": str(payload.get("source_url") or "").strip() or None,
            "metadata_json": json.dumps(metadata, ensure_ascii=False) if isinstance(metadata, (dict, list)) else None,
            "created_by": str(created_by).strip() if created_by else None,
        }

        created = await self.repo.create_invoice(invoice_data, computed_lines)
        result = created.to_dict(include_lines=True)
        await self._emit_event("invoice.created", result)
        if auto_issue:
            await self._emit_event("invoice.issued", result)
        return result

    async def issue_invoice(self, invoice_id: str) -> dict[str, Any]:
        inv = await self.repo.get_invoice(str(invoice_id or "").strip())
        if not inv:
            raise InvoicingNotFoundError(f"Facture introuvable : {invoice_id}")
        if inv.status != "draft":
            raise InvoicingStateError(f"Seule une facture en brouillon peut être émise (statut actuel : {inv.status}).")
        updated = await self.repo.update_invoice(inv.id, {"status": "issued"})
        result = updated.to_dict(include_lines=True)
        await self._emit_event("invoice.issued", result)
        return result

    async def register_payment(
        self,
        invoice_id: str,
        amount: float | str | Decimal,
        *,
        payment_reference: str | None = None,
    ) -> dict[str, Any]:
        inv = await self.repo.get_invoice(str(invoice_id or "").strip())
        if not inv:
            raise InvoicingNotFoundError(f"Facture introuvable : {invoice_id}")
        if inv.status in ("draft", "cancelled", "paid"):
            raise InvoicingStateError(f"Impossible d'enregistrer un paiement sur une facture en statut '{inv.status}'.")

        pay_amt = self._dec(amount, "0").quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if pay_amt <= 0:
            raise InvoicingValidationError("Le montant du paiement doit être > 0.")

        current_due = Decimal(str(inv.amount_due))
        if pay_amt > current_due:
            raise InvoicingValidationError(f"Le paiement ({pay_amt}) dépasse le solde dû ({current_due}).")

        new_paid = (Decimal(str(inv.amount_paid)) + pay_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        new_due = (Decimal(str(inv.total_ttc)) - new_paid).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        new_status = "paid" if new_due == Decimal("0.00") else "partially_paid"

        updates: dict[str, Any] = {
            "amount_paid": new_paid,
            "amount_due": new_due,
            "status": new_status,
        }
        if new_status == "paid":
            updates["paid_at"] = _utcnow()

        updated = await self.repo.update_invoice(inv.id, updates)
        result = updated.to_dict(include_lines=True)
        result["last_payment_amount"] = float(pay_amt)
        result["last_payment_reference"] = payment_reference

        await self._emit_event("invoice.paid" if new_status == "paid" else "invoice.partially_paid", result)
        return result

    async def cancel_invoice(self, invoice_id: str) -> dict[str, Any]:
        inv = await self.repo.get_invoice(str(invoice_id or "").strip())
        if not inv:
            raise InvoicingNotFoundError(f"Facture introuvable : {invoice_id}")
        if Decimal(str(inv.amount_paid)) > 0:
            raise InvoicingStateError("Impossible d'annuler une facture déjà partiellement ou totalement payée.")
        if inv.status == "cancelled":
            return inv.to_dict(include_lines=True)

        updated = await self.repo.update_invoice(inv.id, {"status": "cancelled", "amount_due": Decimal("0.00")})
        result = updated.to_dict(include_lines=True)
        await self._emit_event("invoice.cancelled", result)
        return result

    async def delete_invoice(self, invoice_id: str) -> dict[str, Any]:
        iid = str(invoice_id or "").strip()
        if not iid:
            raise InvoicingValidationError("invoice_id requis.")
        async with self.module.app.db.get_session() as session:
            async with session.begin():
                entity = await self.repo.get_invoice(iid, session=session)
                if not entity:
                    raise InvoicingNotFoundError(f"Facture introuvable : {iid}")
                if entity.status not in ("draft", "cancelled"):
                    raise InvoicingStateError("Seule une facture en brouillon ou annulée peut être supprimée.")
                await self._run_before_delete(entity, iid, session)
                await self.repo.delete_invoice(iid, session=session)
        await self._emit_event("invoice.deleted", {"id": iid})
        return {"id": iid, "deleted": True}
