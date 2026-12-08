from __future__ import annotations

from typing import Any

from sqlalchemy import delete as sqla_delete, func, or_, select

from modules.melodi_invoicing.config import InvoicingConfig
from modules.melodi_invoicing.models.invoice_model import InvoiceLineModel, InvoiceModel


class InvoicingRepository:
    def __init__(self, module: Any) -> None:
        self.module = module

    def _clamp_pagination(self, limit: int | None, offset: int | None) -> tuple[int, int]:
        lim = InvoicingConfig.DEFAULT_LIMIT if limit is None else max(1, min(int(limit), InvoicingConfig.MAX_LIMIT))
        off = 0 if offset is None else max(0, int(offset))
        return lim, off

    async def get_stats(self, *, source_module: str | None = None) -> dict[str, Any]:
        async with self.module.app.db.get_session() as session:
            base = select(InvoiceModel)
            if source_module:
                base = base.where(InvoiceModel.source_module == source_module.strip())
            sub = base.subquery()

            total = int((await session.execute(select(func.count()).select_from(sub))).scalar() or 0)
            draft = int((await session.execute(select(func.count()).select_from(sub).where(sub.c.status == "draft"))).scalar() or 0)
            issued = int((await session.execute(select(func.count()).select_from(sub).where(sub.c.status.in_(["issued", "partially_paid"])))).scalar() or 0)
            paid = int((await session.execute(select(func.count()).select_from(sub).where(sub.c.status == "paid"))).scalar() or 0)
            total_billed = float((await session.execute(select(func.coalesce(func.sum(sub.c.total_ttc), 0)).where(sub.c.status != "cancelled"))).scalar() or 0)
            total_collected = float((await session.execute(select(func.coalesce(func.sum(sub.c.amount_paid), 0)).where(sub.c.status != "cancelled"))).scalar() or 0)
            total_due = float((await session.execute(select(func.coalesce(func.sum(sub.c.amount_due), 0)).where(sub.c.status.in_(["issued", "partially_paid"])))).scalar() or 0)
            return {
                "total": total,
                "draft": draft,
                "issued": issued,
                "paid": paid,
                "total_billed": round(total_billed, 2),
                "total_collected": round(total_collected, 2),
                "total_due": round(total_due, 2),
            }

    async def count_by_prefix(self, prefix: str, session: Any = None) -> int:
        stmt = select(func.count(InvoiceModel.id)).where(InvoiceModel.invoice_number.like(f"{prefix}%"))
        if session is not None:
            return int((await session.execute(stmt)).scalar() or 0)
        async with self.module.app.db.get_session() as own:
            return int((await own.execute(stmt)).scalar() or 0)

    async def list_invoices(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        invoice_type: str | None = None,
        contact_id: str | None = None,
        branch_id: str | None = None,
        source_module: str | None = None,
        source_entity_type: str | None = None,
        source_entity_id: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> tuple[list[InvoiceModel], int]:
        lim, off = self._clamp_pagination(limit, offset)
        async with self.module.app.db.get_session() as session:
            stmt = select(InvoiceModel)
            if status and status in InvoicingConfig.VALID_STATUSES:
                stmt = stmt.where(InvoiceModel.status == status)
            if invoice_type and invoice_type in InvoicingConfig.VALID_TYPES:
                stmt = stmt.where(InvoiceModel.invoice_type == invoice_type)
            if contact_id:
                stmt = stmt.where(InvoiceModel.contact_id == contact_id.strip())
            if branch_id:
                stmt = stmt.where(InvoiceModel.branch_id == branch_id.strip())
            if source_module:
                stmt = stmt.where(InvoiceModel.source_module == source_module.strip())
            if source_entity_type:
                stmt = stmt.where(InvoiceModel.source_entity_type == source_entity_type.strip())
            if source_entity_id:
                stmt = stmt.where(InvoiceModel.source_entity_id == source_entity_id.strip())
            if search:
                q = search.strip().lower()
                stmt = stmt.where(
                    or_(
                        func.lower(InvoiceModel.invoice_number).contains(q),
                        func.lower(InvoiceModel.partner_name).contains(q),
                        func.lower(func.coalesce(InvoiceModel.partner_email, "")).contains(q),
                        func.lower(func.coalesce(InvoiceModel.source_reference, "")).contains(q),
                        func.lower(InvoiceModel.source_module).contains(q),
                    )
                )

            total = int((await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0)
            rows = (
                await session.execute(
                    stmt.order_by(InvoiceModel.created_at.desc()).limit(lim).offset(off)
                )
            ).scalars().all()
            return list(rows), total

    async def get_invoice(self, invoice_id: str, session: Any = None) -> InvoiceModel | None:
        if session is not None:
            return (await session.execute(select(InvoiceModel).where(InvoiceModel.id == invoice_id))).scalar_one_or_none()
        async with self.module.app.db.get_session() as own:
            return (await own.execute(select(InvoiceModel).where(InvoiceModel.id == invoice_id))).scalar_one_or_none()

    async def create_invoice(self, invoice_data: dict[str, Any], lines_data: list[dict[str, Any]]) -> InvoiceModel:
        async with self.module.app.db.get_session() as session:
            inv = InvoiceModel(**invoice_data)
            session.add(inv)
            await session.flush()
            for ln in lines_data:
                session.add(InvoiceLineModel(invoice_id=inv.id, **ln))
            await session.commit()
            await session.refresh(inv)
            return inv

    async def update_invoice(self, invoice_id: str, data: dict[str, Any], session: Any = None) -> InvoiceModel | None:
        if session is not None:
            obj = await self.get_invoice(invoice_id, session=session)
            if not obj:
                return None
            for k, v in data.items():
                setattr(obj, k, v)
            await session.flush()
            await session.refresh(obj)
            return obj
        async with self.module.app.db.get_session() as own:
            obj = await self.get_invoice(invoice_id, session=own)
            if not obj:
                return None
            for k, v in data.items():
                setattr(obj, k, v)
            await own.commit()
            await own.refresh(obj)
            return obj

    async def delete_invoice(self, invoice_id: str, session: Any) -> None:
        await session.execute(sqla_delete(InvoiceModel).where(InvoiceModel.id == invoice_id))
