"""Rotas do ambiente Enterprise (CRM comercial): empresas, contatos, organograma e painel."""
from __future__ import annotations

from fastapi import APIRouter

from .. import schemas as s
from ..services import crm as crm_svc
from ..services import permissions as perm
from .deps import DB, Me

router = APIRouter(prefix="/enterprise", tags=["enterprise"])


@router.get("/summary")
def summary(db: DB, _me: Me):
    return crm_svc.summary(db)


# ---------- empresas ----------
@router.get("/companies", response_model=list[s.CrmCompanyOut])
def list_companies(db: DB, me: Me, status: str | None = None, segment: str | None = None,
                   size: str | None = None, priority: str | None = None, tag: str | None = None,
                   director_id: int | None = None, q: str | None = None):
    rows = crm_svc.list_companies(db, status, segment, size, priority, tag, director_id, q)
    return perm.mark_crm_companies(me, rows)


@router.post("/companies", response_model=s.CrmCompanyOut, status_code=201)
def create_company(body: s.CrmCompanyIn, db: DB, me: Me):
    return perm.mark_crm_companies(me, [crm_svc.create_company(db, me, body.model_dump())])[0]


@router.get("/companies/{company_id}", response_model=s.CrmCompanyOut)
def get_company(company_id: int, db: DB, me: Me):
    return perm.mark_crm_companies(me, [crm_svc.get_company(db, company_id)])[0]


@router.patch("/companies/{company_id}", response_model=s.CrmCompanyOut)
def update_company(company_id: int, body: s.CrmCompanyPatch, db: DB, me: Me):
    perm.require_crm_company(db, me, company_id)
    out = crm_svc.update_company(db, me, company_id, body.model_dump(include=body.model_fields_set))
    return perm.mark_crm_companies(me, [out])[0]


@router.delete("/companies/{company_id}", status_code=204)
def delete_company(company_id: int, db: DB, me: Me):
    perm.require_crm_company(db, me, company_id)
    crm_svc.delete_company(db, company_id)


# ---------- contatos e organograma ----------
@router.get("/companies/{company_id}/contacts", response_model=list[s.CrmContactOut])
def list_contacts(company_id: int, db: DB, me: Me):
    return perm.mark_crm_contacts(db, me, crm_svc.list_contacts(db, company_id))


@router.post("/companies/{company_id}/contacts", response_model=s.CrmContactOut, status_code=201)
def create_contact(company_id: int, body: s.CrmContactIn, db: DB, me: Me):
    perm.require_crm_company(db, me, company_id)
    return perm.mark_crm_contacts(db, me, [crm_svc.create_contact(db, company_id, body.model_dump())])[0]


@router.patch("/contacts/{contact_id}", response_model=s.CrmContactOut)
def update_contact(contact_id: int, body: s.CrmContactPatch, db: DB, me: Me):
    perm.require_crm_contact(db, me, contact_id)
    out = crm_svc.update_contact(db, contact_id, body.model_dump(include=body.model_fields_set))
    return perm.mark_crm_contacts(db, me, [out])[0]


@router.delete("/contacts/{contact_id}", status_code=204)
def delete_contact(contact_id: int, db: DB, me: Me):
    perm.require_crm_contact(db, me, contact_id)
    crm_svc.delete_contact(db, contact_id)


@router.get("/companies/{company_id}/orgchart", response_model=list[s.CrmOrgNode])
def org_chart(company_id: int, db: DB, _me: Me):
    return crm_svc.org_chart(db, company_id)
