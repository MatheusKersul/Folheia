from pydantic import BaseModel, ConfigDict, Field


class CadastroRequest(BaseModel):
    """Requisição de cadastro de novo usuário."""

    nome: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    senha: str = Field(min_length=8, max_length=72)
    consentimento_alertas: bool = False


class LoginRequest(BaseModel):
    """Requisição de autenticação por e-mail e senha."""

    email: str
    senha: str


class MfaVerifyRequest(BaseModel):
    """Segundo fator: token temporário + código TOTP."""

    mfa_token: str
    codigo: str


class MfaCodeRequest(BaseModel):
    """Código TOTP para habilitar/desabilitar o MFA."""

    codigo: str


class VerificarEmailRequest(BaseModel):
    """Token enviado por e-mail para confirmar o endereço."""

    token: str


class UsuarioResponse(BaseModel):
    """Dados públicos do usuário retornados pela API."""

    id: int
    Nome: str
    Email: str
    Permissoes: str
    EmailVerificado: bool = True
    MFAHabilitado: bool = False

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class UsuarioComTokenResponse(UsuarioResponse):
    """Dados do usuário autenticado acompanhados do token JWT."""

    token: str


class RespostaCadastro(BaseModel):
    """Resposta padrão da rota de cadastro."""

    mensagem: str
    usuario: dict
    verificacao_token: str | None = None


class RespostaLogin(BaseModel):
    """Resposta padrão da rota de login (ou desafio de MFA)."""

    mensagem: str
    usuario: dict | None = None
    mfa_required: bool = False
    mfa_token: str | None = None
