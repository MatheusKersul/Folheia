from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from core.audit import registrar_auditoria
from core.config import IS_PRODUCTION
from core.database import get_db
from core.deps import esquema_bearer, get_current_user
from core.security import ErroAutenticacao, ErroCadastro, ErroMFA, decodificar_token
from models.user import User
from schemas.user import (
    CadastroRequest,
    LoginRequest,
    MfaCodeRequest,
    MfaVerifyRequest,
    VerificarEmailRequest,
)
from services import auth_service

router = APIRouter(tags=["Autenticação"])


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def rota_register(
    payload: CadastroRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Cadastra um novo usuário e registra os consentimentos iniciais (LGPD).
    """
    try:
        usuario = auth_service.register_user(
            db=db,
            nome=payload.nome,
            email=payload.email,
            senha_plana=payload.senha,
            consentimento_alertas=payload.consentimento_alertas,
        )
    except ErroCadastro as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro)
        )

    registrar_auditoria(
        db,
        "auth.register",
        usuario_id=usuario["id"],
        entidade="user",
        entidade_id=usuario["id"],
        request=request,
    )
    db.commit()

    resposta = {
        "mensagem": "Usuário cadastrado com sucesso.",
        "usuario": {
            chave: valor
            for chave, valor in usuario.items()
            if chave != "verificacao_token"
        },
    }
    if usuario.get("verificacao_token") and not IS_PRODUCTION:
        # Em produção o token deve ser enviado por e-mail, nunca na resposta.
        resposta["verificacao_token"] = usuario["verificacao_token"]
    return resposta


@router.post("/auth/login")
def rota_login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Autentica por e-mail e senha. Contas com MFA recebem um desafio adicional.
    """
    try:
        resultado = auth_service.login_user(
            db=db, email=payload.email, senha_plana=payload.senha
        )
    except ErroAutenticacao as erro:
        registrar_auditoria(
            db,
            "auth.login.falha",
            request=request,
            detalhes={"motivo": str(erro)},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(erro)
        )

    if resultado["mfa_required"]:
        registrar_auditoria(
            db,
            "auth.login.mfa_desafio",
            usuario_id=resultado["usuario"]["id"],
            request=request,
        )
        db.commit()
        return {
            "mensagem": "Código de verificação necessário.",
            "mfa_required": True,
            "mfa_token": resultado["mfa_token"],
            "usuario": resultado["usuario"],
        }

    registrar_auditoria(
        db,
        "auth.login",
        usuario_id=resultado["usuario"]["id"],
        request=request,
    )
    db.commit()
    return {"mensagem": "Login realizado com sucesso.", "usuario": resultado["usuario"]}


@router.post("/auth/mfa/verify")
def rota_verificar_mfa(
    payload: MfaVerifyRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Segundo fator: troca o token temporário + TOTP por um token de acesso."""
    try:
        resultado = auth_service.verificar_mfa(
            db=db, mfa_token=payload.mfa_token, codigo=payload.codigo
        )
    except ErroAutenticacao as erro:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(erro)
        )
    except ErroMFA as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro)
        )

    registrar_auditoria(
        db,
        "auth.mfa.verificado",
        usuario_id=resultado["usuario"]["id"],
        request=request,
    )
    db.commit()
    return resultado


@router.post("/auth/mfa/setup")
def rota_configurar_mfa(
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Gera o segredo TOTP e a URI para o aplicativo autenticador."""
    try:
        resultado = auth_service.iniciar_mfa(db, usuario)
    except ErroMFA as erro:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(erro)
        )

    registrar_auditoria(
        db, "auth.mfa.setup", usuario_id=usuario.id, request=request
    )
    db.commit()
    return resultado


@router.post("/auth/mfa/enable")
def rota_habilitar_mfa(
    payload: MfaCodeRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Confirma o primeiro código e ativa o MFA na conta."""
    try:
        resultado = auth_service.habilitar_mfa(db, usuario, payload.codigo)
    except ErroMFA as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro)
        )

    registrar_auditoria(
        db, "auth.mfa.habilitado", usuario_id=usuario.id, request=request
    )
    db.commit()
    return resultado


@router.post("/auth/mfa/disable")
def rota_desabilitar_mfa(
    payload: MfaCodeRequest,
    request: Request,
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Desativa o MFA após validar um código vigente."""
    try:
        resultado = auth_service.desabilitar_mfa(db, usuario, payload.codigo)
    except ErroMFA as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro)
        )

    registrar_auditoria(
        db, "auth.mfa.desabilitado", usuario_id=usuario.id, request=request
    )
    db.commit()
    return resultado


@router.post("/auth/verify-email")
def rota_verificar_email(
    payload: VerificarEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Confirma o e-mail a partir do token de verificação."""
    try:
        usuario = auth_service.verificar_email(db, payload.token)
    except ErroAutenticacao as erro:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(erro)
        )

    registrar_auditoria(
        db,
        "auth.email.verificado",
        usuario_id=usuario["id"],
        request=request,
    )
    db.commit()
    return {"mensagem": "E-mail verificado com sucesso.", "usuario": usuario}


@router.get("/auth/me")
def rota_me(usuario: User = Depends(get_current_user)):
    """Retorna os dados públicos do usuário autenticado."""
    return {"usuario": usuario.to_dict()}


@router.post("/auth/logout")
def rota_logout(
    request: Request,
    credenciais: HTTPAuthorizationCredentials = Depends(esquema_bearer),
    usuario: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoga o token atual na denylist do Redis."""
    try:
        payload = decodificar_token(credenciais.credentials)
        auth_service.logout_usuario(payload)
    except Exception:
        # O logout local do cliente não deve falhar por indisponibilidade do Redis.
        pass

    registrar_auditoria(db, "auth.logout", usuario_id=usuario.id, request=request)
    db.commit()
    return {"mensagem": "Sessão encerrada."}
