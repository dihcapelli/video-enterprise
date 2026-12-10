"""CRM comercial (Enterprise): empresas Target, contatos e organograma do cliente.

Regras de acesso ficam em permissions.py (require_crm_*). Aqui ficam as regras de negócio:
duplicidade de empresas, validação do organograma (sem ciclos) e o painel de resumo.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from ..models import CrmCompany, CrmContact
from ..models import now as utcnow
from ..repositories import DirectorRepo
from ..repositories.crm import CrmCompanyRepo, CrmContactRepo
from .errors import Conflict, Invalid, NotFound

STATUSES = ("target", "prospect", "client", "inactive")
PRIORITIES = ("A", "B", "C")


def tags_of(c: CrmCompany) -> list[str]:
    return [t for t in c.tags.split(",") if t]


def company_out(c: CrmCompany, counts: dict[int, int] | None = None) -> dict:
    return {
        "id": c.id, "name": c.name, "segment": c.segment, "size": c.size, "city": c.city, "state": c.state,
        "website": c.website, "status": c.status, "priority": c.priority, "source": c.source,
        "tags": tags_of(c), "notes": c.notes, "director_id": c.director_id,
        "contacts_count": (counts or {}).get(c.id, 0),
        "created_at": c.created_at, "updated_at": c.updated_at,
    }


def contact_out(c: CrmContact) -> dict:
    return {
        "id": c.id, "company_id": c.company_id, "name": c.name, "job_title": c.job_title,
        "department": c.department, "email": c.email, "phone": c.phone, "linkedin": c.linkedin,
        "role_in_deal": c.role_in_deal, "relationship": c.relationship, "reports_to_id": c.reports_to_id,
        "last_contact_at": c.last_contact_at, "notes": c.notes, "created_at": c.created_at,
    }


def _company(session: Session, company_id: int) -> CrmCompany:
    c = CrmCompanyRepo(session).get(company_id)
    if not c:
        raise NotFound("Empresa não encontrada")
    return c


def _check_director(session: Session, director_id: int | None) -> None:
    if director_id is not None and not DirectorRepo(session).get(director_id):
        raise Invalid("Diretor responsável não encontrado")


def _check_duplicate(session: Session, name: str, city: str, ignore_id: int | None = None) -> None:
    """Mesmo nome na mesma cidade é, quase certamente, a mesma empresa cadastrada duas vezes."""
    rows = CrmCompanyRepo(session).list(
        func.lower(CrmCompany.name) == name.strip().lower(),
        func.lower(CrmCompany.city) == (city or "").strip().lower(),
    )
    if any(r.id != ignore_id for r in rows):
        raise Conflict(f"Já existe uma empresa chamada \"{name.strip()}\" nesta cidade.")


# ---------------------------------------------------------------- empresas
def list_companies(session: Session, status: str | None = None, segment: str | None = None,
                   size: str | None = None, priority: str | None = None, tag: str | None = None,
                   director_id: int | None = None, q: str | None = None) -> list[dict]:
    repo = CrmCompanyRepo(session)
    rows = repo.list(
        CrmCompany.status == status if status else None,
        func.lower(CrmCompany.segment) == segment.strip().lower() if segment else None,
        CrmCompany.size == size if size else None,
        CrmCompany.priority == priority if priority else None,
        CrmCompany.director_id == director_id if director_id else None,
        CrmCompany.name.icontains(q.strip(), autoescape=True) if q and q.strip() else None,
        order_by=[CrmCompany.priority, func.lower(CrmCompany.name)],
    )
    if tag:
        rows = [c for c in rows if tag.strip().lower() in tags_of(c)]
    counts = repo.contact_counts()
    return [company_out(c, counts) for c in rows]


def get_company(session: Session, company_id: int) -> dict:
    return company_out(_company(session, company_id), CrmCompanyRepo(session).contact_counts())


def create_company(session: Session, me: int, data: dict) -> dict:
    data = dict(data)
    _check_duplicate(session, data["name"], data.get("city", ""))
    if data.get("director_id") is None:
        data["director_id"] = me
    _check_director(session, data["director_id"])
    data["tags"] = ",".join(data.get("tags") or [])
    data["name"] = data["name"].strip()
    c = CrmCompanyRepo(session).create(**data)
    session.commit()
    return company_out(c)


def update_company(session: Session, me: int, company_id: int, changes: dict) -> dict:
    """`changes` traz só o que o cliente enviou. Empresa sem responsável passa a ser de quem a edita."""
    c = _company(session, company_id)
    changes = dict(changes)
    if "name" in changes and changes["name"] is None:
        raise Invalid("O nome da empresa não pode ficar vazio")
    for required in ("status", "priority", "size", "segment", "city", "state", "website", "source", "notes"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    if "tags" in changes:
        changes["tags"] = ",".join(changes["tags"] or [])
    if "name" in changes or "city" in changes:
        _check_duplicate(session, changes.get("name", c.name), changes.get("city", c.city), ignore_id=c.id)
    if "name" in changes:
        changes["name"] = changes["name"].strip()
    if "director_id" in changes:
        _check_director(session, changes["director_id"])
    elif c.director_id is None:
        changes["director_id"] = me
    changes["updated_at"] = utcnow()
    CrmCompanyRepo(session).update(c, **changes)
    session.commit()
    return company_out(c, CrmCompanyRepo(session).contact_counts())


def delete_company(session: Session, company_id: int) -> None:
    c = _company(session, company_id)
    # apaga os contatos junto (também em bancos sem ON DELETE CASCADE ativo)
    session.execute(delete(CrmContact).where(CrmContact.company_id == c.id))
    CrmCompanyRepo(session).delete(c)
    session.commit()


# ---------------------------------------------------------------- contatos
def list_contacts(session: Session, company_id: int) -> list[dict]:
    _company(session, company_id)
    return [contact_out(c) for c in CrmContactRepo(session).of_company(company_id)]


def _check_boss(session: Session, company_id: int, contact_id: int | None, boss_id: int | None) -> None:
    """O chefe é da mesma empresa e a cadeia de chefes nunca volta para o próprio contato."""
    if boss_id is None:
        return
    repo = CrmContactRepo(session)
    boss = repo.get(boss_id)
    if not boss or boss.company_id != company_id:
        raise Invalid("O chefe precisa ser um contato da mesma empresa.")
    if contact_id is None:
        return
    if boss_id == contact_id:
        raise Invalid("Um contato não pode ser chefe de si mesmo.")
    seen: set[int] = set()
    cur: CrmContact | None = boss
    while cur is not None and cur.id not in seen:
        if cur.id == contact_id:
            raise Invalid("Isso criaria um ciclo no organograma.")
        seen.add(cur.id)
        cur = repo.get(cur.reports_to_id) if cur.reports_to_id else None


def create_contact(session: Session, company_id: int, data: dict) -> dict:
    _company(session, company_id)
    data = dict(data)
    data["name"] = data["name"].strip()
    _check_boss(session, company_id, None, data.get("reports_to_id"))
    c = CrmContactRepo(session).create(company_id=company_id, **data)
    session.commit()
    return contact_out(c)


def update_contact(session: Session, contact_id: int, changes: dict) -> dict:
    repo = CrmContactRepo(session)
    c = repo.get(contact_id)
    if not c:
        raise NotFound("Contato não encontrado")
    changes = dict(changes)
    for required in ("role_in_deal", "relationship", "job_title", "department", "email", "phone", "linkedin", "notes"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    if "name" in changes:
        if not changes["name"] or not changes["name"].strip():
            raise Invalid("O nome do contato não pode ficar vazio")
        changes["name"] = changes["name"].strip()
    if "reports_to_id" in changes:
        _check_boss(session, c.company_id, c.id, changes["reports_to_id"])
    repo.update(c, **changes)
    session.commit()
    return contact_out(c)


def delete_contact(session: Session, contact_id: int) -> None:
    repo = CrmContactRepo(session)
    c = repo.get(contact_id)
    if not c:
        raise NotFound("Contato não encontrado")
    for sub in repo.subordinates(c.id):  # quem respondia a ele passa a ficar no topo
        sub.reports_to_id = None
    session.flush()
    repo.delete(c)
    session.commit()


def org_chart(session: Session, company_id: int) -> list[dict]:
    """Árvore do organograma: contatos sem chefe (ou com chefe inválido) ficam no topo."""
    _company(session, company_id)
    contacts = CrmContactRepo(session).of_company(company_id)
    by_id = {c.id: c for c in contacts}

    def parent_of(c: CrmContact) -> int | None:
        if c.reports_to_id not in by_id:
            return None
        seen, cur = {c.id}, by_id[c.reports_to_id]
        while True:  # ciclo (não deveria existir): trata como topo em vez de entrar em loop
            if cur.id in seen:
                return None
            seen.add(cur.id)
            if cur.reports_to_id not in by_id:
                return c.reports_to_id
            cur = by_id[cur.reports_to_id]

    nodes = {c.id: {"id": c.id, "name": c.name, "job_title": c.job_title, "department": c.department,
                    "role_in_deal": c.role_in_deal, "relationship": c.relationship, "children": []}
             for c in contacts}
    roots: list[dict] = []
    for c in contacts:
        parent = parent_of(c)
        (nodes[parent]["children"] if parent else roots).append(nodes[c.id])
    return roots


# ---------------------------------------------------------------- painel
def summary(session: Session) -> dict:
    repo = CrmCompanyRepo(session)
    companies = repo.list()
    counts = repo.contact_counts()
    by_status = Counter(c.status for c in companies)
    by_priority = Counter(c.priority for c in companies)
    segments = Counter(c.segment for c in companies if c.segment)
    # empresas em prospecção sem nenhum contato cadastrado: o primeiro buraco a fechar
    orphans = [c for c in companies if c.status in ("target", "prospect") and not counts.get(c.id)]
    recent = sorted(companies, key=lambda c: (c.created_at, c.id), reverse=True)[:5]
    return {
        "companies": len(companies),
        "contacts": sum(counts.values()),
        "by_status": {s: by_status.get(s, 0) for s in STATUSES},
        "by_priority": {p: by_priority.get(p, 0) for p in PRIORITIES},
        "top_segments": [{"segment": seg, "count": n} for seg, n in segments.most_common(6)],
        "without_contacts": [{"id": c.id, "name": c.name, "priority": c.priority} for c in orphans[:8]],
        "without_contacts_total": len(orphans),
        "recent": [{"id": c.id, "name": c.name, "status": c.status} for c in recent],
    }
