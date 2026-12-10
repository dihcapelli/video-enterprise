"""Repositórios do CRM comercial (Enterprise)."""
from __future__ import annotations

from sqlalchemy import func, select

from .. import models as m
from .base import Repository


class CrmCompanyRepo(Repository[m.CrmCompany]):
    model = m.CrmCompany

    def contact_counts(self) -> dict[int, int]:
        """Quantidade de contatos por empresa (uma consulta só)."""
        stmt = select(m.CrmContact.company_id, func.count()).group_by(m.CrmContact.company_id)
        return {company_id: n for company_id, n in self.session.execute(stmt)}


class CrmContactRepo(Repository[m.CrmContact]):
    model = m.CrmContact

    def of_company(self, company_id: int) -> list[m.CrmContact]:
        return self.list(m.CrmContact.company_id == company_id, order_by=func.lower(m.CrmContact.name))

    def subordinates(self, contact_id: int) -> list[m.CrmContact]:
        return self.list(m.CrmContact.reports_to_id == contact_id)
