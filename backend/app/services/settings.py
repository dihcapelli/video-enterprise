"""Configurações de negócio editáveis (XP, curva de level, limites de alerta)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from ..repositories import SettingRepo

# Perguntas do checklist: uma linha de ajuste por pergunta (checklist_q1, checklist_q2...), porque cada
# valor de ajuste guarda até 200 caracteres. Sem nenhuma gravada, valem as padrão.
CHECKLIST_KEY = "checklist_q"
CHECKLIST_MAX = 15
CHECKLIST_LEN = 200
CHECKLIST_QUESTIONS = (
    "Originalidade: o roteiro tem ângulo, opinião ou análise própria do canal (não é só narração de fatos)",
    "Variedade: gancho, estrutura e miniatura diferentes dos últimos vídeos do canal",
    "Músicas, efeitos e trechos de terceiros: licenciados, livres ou curtos e com comentário",
    "Imagens e personagens: nenhum personagem protegido desenhado; referências oficiais só em trechos curtos",
    "Fatos e números conferidos, sem nenhum [VERIFICAR] sobrando no roteiro",
    "Conteúdo realista feito com IA: marcado como \"alterado ou sintético\" no upload do YouTube",
    "Título e miniatura combinam com o que o vídeo entrega (sem isca enganosa)",
)
CHECKLIST_DEFAULT = "\n".join(CHECKLIST_QUESTIONS)

DEFAULTS: dict[str, object] = {
    "task_xp_default": 20,  # XP de uma tarefa sem valor próprio
    "level_base_xp": 100,  # XP para ir do level 1 ao 2
    "level_growth": 1.25,  # cada level exige 25% a mais que o anterior
    "stall_days": 5,  # item sem movimentação há N dias = "parado"
    "due_soon_days": 2,  # prazo vencendo em até N dias = aviso
    "idle_days": 7,  # calendário: plataforma sem meta e sem publicar há N dias = aviso
    "publish_risk_days": 2,  # calendário: vai ao ar em até N dias e não está na última etapa = em risco
    "checklist_on": True,  # concluir a última etapa (publicar) exige o checklist de risco
    "currency": "BRL",
}


def _cast(key: str, raw: str):
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return raw in ("1", "true", "True")
    if isinstance(default, int):
        return int(float(raw))
    if isinstance(default, float):
        return float(raw)
    return raw


def get_all(session: Session) -> dict:
    from .request_cache import cached

    def load() -> dict:
        stored = {s.key: s.value for s in SettingRepo(session).list()}
        out = {k: _cast(k, stored[k]) if k in stored else v for k, v in DEFAULTS.items()}
        qs = [stored[f"{CHECKLIST_KEY}{i}"] for i in range(1, CHECKLIST_MAX + 1) if stored.get(f"{CHECKLIST_KEY}{i}")]
        out["checklist_questions"] = "\n".join(qs) if qs else CHECKLIST_DEFAULT
        return out

    return dict(cached(session, "settings", load))  # cópia: quem chama pode alterar o dict


def _save_questions(session: Session, text: str) -> None:
    from .errors import Invalid

    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        raise Invalid("O checklist precisa de pelo menos 1 pergunta.")
    if len(lines) > CHECKLIST_MAX:
        raise Invalid(f"No máximo {CHECKLIST_MAX} perguntas no checklist.")
    if any(len(ln) > CHECKLIST_LEN for ln in lines):
        raise Invalid(f"Cada pergunta do checklist pode ter até {CHECKLIST_LEN} caracteres.")
    repo = SettingRepo(session)
    for i in range(1, CHECKLIST_MAX + 1):
        row = repo.get(f"{CHECKLIST_KEY}{i}")
        value = lines[i - 1] if i <= len(lines) else ""
        if row:
            row.value = value
        elif value:
            repo.create(key=f"{CHECKLIST_KEY}{i}", value=value)


def update(session: Session, changes: dict) -> dict:
    repo = SettingRepo(session)
    if changes.get("checklist_questions") is not None:
        _save_questions(session, changes["checklist_questions"])
    for key, value in changes.items():
        if key not in DEFAULTS or value is None:
            continue
        row = repo.get(key)
        if row:
            row.value = str(value)
        else:
            repo.create(key=key, value=str(value))
    session.commit()
    return get_all(session)
