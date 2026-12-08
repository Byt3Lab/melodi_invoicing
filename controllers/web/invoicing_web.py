from __future__ import annotations

from core.page_builder import Component, Page
from core.routing import Request, Response
from core.routing.decorator import require_permission
from base.components import admin_layout


class InvoicingWebController:
    """Contrôleur Web SPA pour MELODI Facturation (/admin/melodi_invoicing/). Zéro requête DB."""

    @staticmethod
    @require_permission("melodi_invoicing.invoicing:read")
    async def index(request: Request, response: Response):
        content = Component(module_name="melodi_invoicing", name="invoicing_shell")
        content.add_template("spa/invoicing_shell.html")
        page = Page("MELODI Facturation", admin_layout(content))
        return await response.render_page(page)
