from typing import Optional

from sqlalchemy.orm import Session

from core.config import (
    EMAIL_REGEX,
    PERMISSOES_VALIDAS,
    REQUIRE_EMAIL_VERIFICATION,
)
from core.security import (
    ErroAutenticacao,
    ErroCadastro,
    ErroMFA,
    ErroToken,
    decodificar_token,
    gerar_hash_senha,
    gerar_segredo_totp,
    gerar_token,
    gerar_token_mfa,
    gerar_token_verificacao_email,
    montar_uri_totp,
    revogar_token,
    validar_codigo_totp,
    validar_forca_senha,
    verificar_senha,
)
from crud.crud_user import create_user, get_user_by_email, get_user_by_id
from models.privacy import Consent

CONSENTIMENTOS_PADRAO = {
    "privacidade": True,
    "alertas_preco": False,
    "comunicacoes_marketing": False,
}


def _dados_publicos(usuario) -> dict:
    return {
        "id": usuario.id,
        "Nome": usuario.nome,
        "Email": usuario.email,
        "Permissoes": usuario.permissoes,
        "EmailVerificado": bool(usuario.email_verified),
        "MFAHabilitado": bool(usuario.mfa_enabled),
    }


def _registrar_consentimentos(db: Session, usuario_id: int, alertas: bool) -> None:
    for finalidade, concedido in CONSENTIMENTOS_PADRAO.items():
        if finalidade == "alertas_preco":
            concedido = bool(alertas)
        db.add(
            Consent(
                id_usuario=usuario_id,
                finalidade=finalidade,
                concedido=concedido,
                versao_politica="1.0",
            )
        )


def register_user(
    db: Session,
    nome: str,
    email: str,
    senha_plana: str,
    permissoes: Optional[str] = None,
    consentimento_alertas: bool = False,
) -> dict:
    """
    Regra de negócio para cadastro de novo usuário:
    - Validação de campos obrigatórios, e-mail e força da senha.
    - Verificação de unicidade de e-mail no banco via ORM.
    - Hash seguro da senha via bcrypt.
    - Consentimentos iniciais (LGPD/GDPR).
    - Persistência via CRUD ORM.
    """
    nome_limpo = (nome or "").strip()
    email_limpo = (email or "").strip().lower()

    if not nome_limpo or not email_limpo or not senha_plana:
        raise ErroCadastro("Nome, e-mail e senha são obrigatórios.")

    if not EMAIL_REGEX.match(email_limpo):
        raise ErroCadastro("Formato de e-mail inválido.")

    validar_forca_senha(senha_plana)

    if permissoes is not None and permissoes not in PERMISSOES_VALIDAS:
        raise ErroCadastro("Permissão inválida.")

    if get_user_by_email(db, email_limpo):
        raise ErroCadastro("E-mail já cadastrado.")

    senha_hash = gerar_hash_senha(senha_plana)

    usuario = create_user(
        db=db,
        nome=nome_limpo,
        email=email_limpo,
        senha_hash=senha_hash,
        permissoes=permissoes or "usuario",
    )

    usuario.email_verified = not REQUIRE_EMAIL_VERIFICATION
    _registrar_consentimentos(db, usuario.id, consentimento_alertas)
    db.commit()
    db.refresh(usuario)

    dados = _dados_publicos(usuario)
    dados["verificacao_token"] = (
        gerar_token_verificacao_email(usuario.id, usuario.email)
        if REQUIRE_EMAIL_VERIFICATION
        else None
    )
    return dados


def login_user(db: Session, email: str, senha_plana: str) -> dict:
    """
    Autentica por e-mail e senha. Se o MFA estiver ativo, devolve apenas um
    token temporário de segundo fator; o token de acesso só é emitido após o
    TOTP correto.
    """
    email_limpo = (email or "").strip().lower()

    if not email_limpo or not senha_plana:
        raise ErroAutenticacao("E-mail ou senha incorretos.")

    usuario = get_user_by_email(db, email_limpo)

    if (
        not usuario
        or not usuario.ativo
        or not verificar_senha(senha_plana, usuario.senha)
    ):
        raise ErroAutenticacao("E-mail ou senha incorretos.")

    if REQUIRE_EMAIL_VERIFICATION and not usuario.email_verified:
        raise ErroAutenticacao(
            "E-mail ainda não verificado. Confirme o endereço antes de entrar."
        )

    dados = _dados_publicos(usuario)

    if usuario.mfa_enabled:
        return {
            "mfa_required": True,
            "mfa_token": gerar_token_mfa(usuario.id),
            "usuario": dados,
        }

    dados["token"] = gerar_token(dados, amr=["pwd"])
    return {"mfa_required": False, "usuario": dados}


def verificar_email(db: Session, token: str) -> dict:
    """Confirma o e-mail a partir do token de verificação."""
    try:
        payload = decodificar_token(token, tipo="email_verify")
    except ErroToken as erro:
        raise ErroAutenticacao(str(erro))

    usuario = get_user_by_id(db, int(payload["sub"]))
    if usuario is None or not usuario.ativo:
        raise ErroAutenticacao("Conta não encontrada ou inativa.")

    usuario.email_verified = True
    db.commit()
    db.refresh(usuario)
    return _dados_publicos(usuario)


def iniciar_mfa(db: Session, usuario) -> dict:
    """Gera um segredo TOTP pendente de confirmação pelo usuário."""
    if usuario.mfa_enabled:
        raise ErroMFA("O MFA já está habilitado para esta conta.")

    segredo = gerar_segredo_totp()
    usuario.totp_secret = segredo
    db.commit()

    return {
        "segredo": segredo,
        "otpauth_uri": montar_uri_totp(segredo, usuario.email),
        "mensagem": "Escaneie o segredo no aplicativo autenticador e confirme o código.",
    }


def habilitar_mfa(db: Session, usuario, codigo: str) -> dict:
    """Ativa o MFA depois de validar o primeiro código TOTP."""
    if not usuario.totp_secret:
        raise ErroMFA("Inicie a configuração do MFA antes de habilitá-lo.")
    if not validar_codigo_totp(usuario.totp_secret, codigo):
        raise ErroMFA("Código TOTP inválido ou expirado.")

    usuario.mfa_enabled = True
    db.commit()
    return {"mensagem": "MFA habilitado com sucesso.", "mfa_habilitado": True}


def desabilitar_mfa(db: Session, usuario, codigo: str) -> dict:
    """Desativa o MFA somente após validar um código vigente."""
    if not usuario.mfa_enabled or not usuario.totp_secret:
        raise ErroMFA("O MFA não está habilitado.")
    if not validar_codigo_totp(usuario.totp_secret, codigo):
        raise ErroMFA("Código TOTP inválido ou expirado.")

    usuario.mfa_enabled = False
    usuario.totp_secret = None
    db.commit()
    return {"mensagem": "MFA desabilitado com sucesso.", "mfa_habilitado": False}


def verificar_mfa(db: Session, mfa_token: str, codigo: str) -> dict:
    """Troca o token temporário + TOTP por um token de acesso completo."""
    try:
        payload = decodificar_token(mfa_token, tipo="mfa")
    except ErroToken as erro:
        raise ErroAutenticacao(str(erro))

    usuario = get_user_by_id(db, int(payload["sub"]))
    if usuario is None or not usuario.ativo or not usuario.mfa_enabled:
        raise ErroAutenticacao("Desafio de MFA inválido.")

    if not usuario.totp_secret or not validar_codigo_totp(usuario.totp_secret, codigo):
        raise ErroMFA("Código TOTP inválido ou expirado.")

    dados = _dados_publicos(usuario)
    dados["token"] = gerar_token(dados, amr=["pwd", "otp"])
    return {"mensagem": "Login realizado com sucesso.", "usuario": dados}


def logout_usuario(payload: dict) -> None:
    """Revoga o token atual na denylist do Redis."""
    revogar_token(payload)
