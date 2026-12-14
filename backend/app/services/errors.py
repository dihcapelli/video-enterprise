class DomainError(Exception):
    status = 400
    code: str | None = None  # identificador estável para a tela reagir (ex.: abrir o checklist)

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFound(DomainError):
    status = 404


class Conflict(DomainError):
    status = 409


class Invalid(DomainError):
    status = 422


class Unauthorized(DomainError):
    status = 401


class Forbidden(DomainError):
    status = 403


class TooManyAttempts(DomainError):
    status = 429


class ChecklistRequired(Conflict):
    """Concluir a última etapa (publicar) sem o checklist de risco confirmado."""

    code = "checklist_required"
