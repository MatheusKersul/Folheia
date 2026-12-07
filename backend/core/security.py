"""Primitivas de autenticação do Folheia.

Concentra hashing de senha (bcrypt), emissão/validação de JWT, TOTP usado no
MFA e revogação de tokens via Redis. Nenhuma senha em texto plano é persistida.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote

import bcrypt
import jwt

from core.redis_client import (
    redis_client,
    redis_disponivel,
    registrar_falha_redis,
    registrar_sucesso_redis,
)
from core.config import (
    BCRYPT_MAX_BYTES,
    EMAIL_VERIFY_TOKEN_MINUTOS,
    JWT_ALGORITHM,
    JWT_EXPIRACAO_MINUTOS,
    JWT_SECRET_KEY,
    MFA_ISSUER,
    MFA_TOKEN_MINUTOS,
    MFA_TOTP_DIGITOS,
    MFA_TOTP_INTERVALO,
    MFA_TOTP_JANELA,
    SENHA_MINIMA_CARACTERES,
)


# ------------------------- Exceções de domínio -------------------------
class ErroCadastro(Exception):
    """Falha de validação ou regra de negócio no cadastro."""


class ErroAutenticacao(Exception):
    """Credenciais inválidas no login."""


class ErroToken(Exception):
    """Token JWT ausente, inválido, expirado ou sem identificação."""


class ErroMFA(Exception):
    """Código TOTP inválido ou configuração de MFA inconsistente."""


# ------------------------ Utilitários de senha -------------------------
def validar_forca_senha(senha_plana: str) -> None:
    """Aplica a política mínima de senha antes de gerar o hash."""
    if not senha_plana:
        raise ErroCadastro("A senha é obrigatória.")
    if len(senha_plana) < SENHA_MINIMA_CARACTERES:
        raise ErroCadastro(
            f"A senha deve ter pelo menos {SENHA_MINIMA_CARACTERES} caracteres."
        )
    if len(senha_plana.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ErroCadastro("A senha é muito longa (máximo de 72 bytes).")
    if not any(caractere.isalpha() for caractere in senha_plana):
        raise ErroCadastro("A senha deve conter pelo menos uma letra.")
    if not any(caractere.isdigit() for caractere in senha_plana):
        raise ErroCadastro("A senha deve conter pelo menos um número.")


def gerar_hash_senha(senha_plana: str) -> str:
    """Gera o hash bcrypt (com salt aleatório) de uma senha em texto plano."""
    if len(senha_plana.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ErroCadastro("A senha é muito longa (máximo de 72 bytes).")

    salt = bcrypt.gensalt()
    return bcrypt.hashpw(senha_plana.encode("utf-8"), salt).decode("utf-8")


def verificar_senha(senha_plana: str, senha_hash: str) -> bool:
    """Compara a senha em texto plano com o hash salvo no banco."""
    try:
        return bcrypt.checkpw(
            senha_plana.encode("utf-8"), senha_hash.encode("utf-8")
        )
    except (ValueError, TypeError):
        # Hash corrompido ou formato inesperado nunca deve autenticar
        return False


# ------------------------------- JWT ----------------------------------
def _payload_base(sub: str, tipo: str, minutos: int, extra: dict | None = None) -> dict:
    agora = datetime.now(timezone.utc)
    payload = {
        "sub": str(sub),
        "type": tipo,
        "jti": str(uuid.uuid4()),
        "iat": agora,
        "exp": agora + timedelta(minutes=minutos),
    }
    if extra:
        payload.update(extra)
    return payload


def gerar_token(
    usuario: dict,
    tipo: str = "access",
    amr: Optional[list[str]] = None,
    minutos: Optional[int] = None,
) -> str:
    """Gera um token JWT de acesso (ou de outro tipo) para o usuário autenticado."""
    user_id = usuario.get("id")
    email = usuario.get("Email") or usuario.get("email")
    permissoes = usuario.get("Permissoes") or usuario.get("permissoes")
    mfa_habilitado = bool(usuario.get("mfa_enabled") or usuario.get("MFAHabilitado"))

    payload = _payload_base(
        sub=str(user_id),
        tipo=tipo,
        minutos=minutos or JWT_EXPIRACAO_MINUTOS,
        extra={
            "email": email,
            "permissoes": permissoes,
            "amr": amr or (["pwd", "otp"] if mfa_habilitado else ["pwd"]),
            "email_verified": bool(usuario.get("email_verified", True)),
        },
    )
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def gerar_token_mfa(usuario_id: int) -> str:
    """Token temporário de curta duração emitido após a senha correta."""
    return _codificar(
        _payload_base(str(usuario_id), "mfa", MFA_TOKEN_MINUTOS)
    )


def gerar_token_verificacao_email(usuario_id: int, email: str) -> str:
    """Token de uso único para confirmar o endereço de e-mail."""
    return _codificar(
        _payload_base(
            str(usuario_id),
            "email_verify",
            EMAIL_VERIFY_TOKEN_MINUTOS,
            extra={"email": email},
        )
    )


def _codificar(payload: dict) -> str:
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decodificar_token(token: str, tipo: str = "access") -> dict:
    """
    Valida assinatura, expiração, identificador e tipo do token.

    Lança ``ErroToken`` para qualquer token ausente, adulterado, expirado ou
    de tipo incompatível com a operação solicitada.
    """
    if not token:
        raise ErroToken("Token ausente.")

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError:
        raise ErroToken("Token inválido ou expirado.")

    if not payload.get("sub"):
        raise ErroToken("Token sem identificação de usuário.")

    token_tipo = payload.get("type")
    if tipo == "access":
        # Tokens legados (sem claim "type") continuam válidos como acesso.
        if token_tipo not in (None, "access"):
            raise ErroToken("Tipo de token incompatível com esta operação.")
    elif token_tipo != tipo:
        raise ErroToken("Tipo de token incompatível com esta operação.")

    if token_revogado(payload):
        raise ErroToken("Token revogado.")

    return payload


# ----------------------- Revogação de tokens --------------------------
def revogar_token(payload: dict) -> None:
    """Coloca o ``jti`` de um token na denylist até sua expiração natural."""
    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti or not exp:
        return

    ttl = max(1, int(exp) - int(time.time()))
    try:
        if not redis_disponivel():
            return
        redis_client.setex(f"revoked:jti:{jti}", ttl, "1")
        registrar_sucesso_redis()
    except Exception:
        # A revogação é defesa em profundidade: indisponibilidade do Redis não
        # pode impedir o logout local do cliente.
        registrar_falha_redis()
        return


def token_revogado(payload: dict) -> bool:
    """Consulta a denylist de tokens, com fallback seguro quando o Redis cai."""
    jti = payload.get("jti")
    if not jti:
        return False

    try:
        if not redis_disponivel():
            return False
        existe = bool(redis_client.exists(f"revoked:jti:{jti}"))
        registrar_sucesso_redis()
        return existe
    except Exception:
        registrar_falha_redis()
        return False


# ------------------------------- TOTP ---------------------------------
def gerar_segredo_totp() -> str:
    """Gera um segredo TOTP em base32 (20 bytes de entropia)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decodificar_segredo(segredo: str) -> bytes:
    normalizado = (segredo or "").strip().replace(" ", "").upper()
    padding = "=" * ((8 - len(normalizado) % 8) % 8)
    return base64.b32decode(normalizado + padding, casefold=True)


def gerar_codigo_totp(segredo: str, timestamp: Optional[int] = None) -> str:
    """Gera o código TOTP de 6 dígitos para o intervalo atual."""
    contador = int((timestamp or time.time()) // MFA_TOTP_INTERVALO)
    chave = _decodificar_segredo(segredo)
    digest = hmac.new(chave, struct.pack(">Q", contador), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    codigo = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(codigo % (10 ** MFA_TOTP_DIGITOS)).zfill(MFA_TOTP_DIGITOS)


def validar_codigo_totp(
    segredo: str, codigo: str, janela: Optional[int] = None
) -> bool:
    """Valida um código TOTP aceitando pequena tolerância de relógio."""
    if not segredo or not codigo:
        return False

    codigo = "".join(caractere for caractere in str(codigo) if caractere.isdigit())
    if len(codigo) != MFA_TOTP_DIGITOS:
        return False

    tolerancia = MFA_TOTP_JANELA if janela is None else janela
    agora = int(time.time())
    for deslocamento in range(-tolerancia, tolerancia + 1):
        esperado = gerar_codigo_totp(
            segredo, timestamp=agora + (deslocamento * MFA_TOTP_INTERVALO)
        )
        if hmac.compare_digest(codigo, esperado):
            return True
    return False


def montar_uri_totp(segredo: str, email: str) -> str:
    """Monta a URI ``otpauth://`` consumida por aplicativos autenticadores."""
    rotulo = quote(f"{MFA_ISSUER}:{email or 'usuario'}")
    return (
        f"otpauth://totp/{rotulo}?secret={segredo}"
        f"&issuer={quote(MFA_ISSUER)}"
        f"&algorithm=SHA1&digits={MFA_TOTP_DIGITOS}"
        f"&period={MFA_TOTP_INTERVALO}"
    )
