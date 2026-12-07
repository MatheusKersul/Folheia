from pydantic import BaseModel, Field


class AtualizarPerfilRequest(BaseModel):
    """Campos editáveis pelo próprio titular."""

    nome: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, min_length=3, max_length=255)


class ConsentimentoItem(BaseModel):
    finalidade: str
    concedido: bool
    versao_politica: str = "1.0"
    atualizado_em: str | None = None


class AtualizarConsentimentosRequest(BaseModel):
    """Mapa finalidade -> concedido (ex.: {"alertas_preco": false})."""

    consentimentos: dict[str, bool]


class ExclusaoContaRequest(BaseModel):
    """Confirmação explícita para exclusão/anonimização da conta."""

    confirmacao: str
    senha: str


class PerfilResponse(BaseModel):
    id: int
    nome: str
    email: str
    permissoes: str
    email_verificado: bool
    mfa_habilitado: bool
    criado_em: str | None = None
    consentimentos: list[ConsentimentoItem] = []
