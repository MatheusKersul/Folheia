# PRD de Segurança — Implementação no Folheia

Documento de apoio à revisão da branch `feature/security-prd`. O recorte exclui
criptografia (TLS/ACM, KMS, HMAC e gestão de chaves), conforme decisão do time.

## 1. Controles implementados

| Requisito | Implementação | Evidência |
|---|---|---|
| RF01 — MFA e sessão | TOTP de 6 dígitos, segredo por usuário, desafio `mfa_token` de curta duração | `core/security.py`, `services/auth_service.py`, `routers/auth.py`, `test_security.py` |
| RF02 — RBAC/ABAC | `require_role("admin")` em todo `/admin/*`; escopo de dados sempre pelo `sub` do JWT | `core/deps.py`, `routers/admin.py`, `test_security.py` |
| RF03 — Privacidade | consentimentos por finalidade, exportação JSON/CSV, exclusão com anonimização, retenção | `models/privacy.py`, `services/privacy_service.py`, `routers/profile.py` |
| RF04 — Anti-Sybil | senha mínima, rate limit distribuído com fallback local, verificação de e-mail opcional | `core/rate_limit_redis.py`, `core/config.py`, `routers/auth.py` |
| RNF03 — Auditoria | `audit_log` com usuário, ação, entidade, IP, user-agent e request-id | `core/audit.py`, `models/privacy.py` |
| RNF04 — Réplica | RDS Multi-AZ, `PubliclyAccessible=false`, `DeletionProtection=true` | `infra/aws/config.py`, `infra/aws/rds.py` |
| Painel admin | CRUD de fontes, moderação de denúncias e consulta de auditoria | `routers/admin.py`, `pages/AdminFontes.jsx`, `pages/AdminModeracao.jsx` |

## 2. Fluxos principais

### MFA

1. `POST /auth/mfa/setup` (autenticado) gera segredo base32 e URI `otpauth://`.
2. `POST /auth/mfa/enable` valida o primeiro TOTP e ativa o MFA.
3. `POST /auth/login` passa a devolver `mfa_required=true` + `mfa_token`.
4. `POST /auth/mfa/verify` troca o token temporário + TOTP por token de acesso.
5. Tokens de acesso de contas com MFA exigem `amr` contendo `otp`.

### Exclusão de conta

1. `DELETE /perfil` exige senha e a palavra `EXCLUIR`.
2. Biblioteca, vínculos e edições próprias são removidos.
3. Nome/e-mail/senha são anonimizados, `status=deleted` e `deleted_at` é gravado.
4. Consents são revogados; o token antigo deixa de autenticar.
5. `scripts/purge_deleted_users.py` apaga definitivamente após o prazo.

### Moderação

1. Usuário autenticado cria denúncia em `POST /denuncias`.
2. Admin lista em `GET /admin/denuncias` e decide em `PATCH /admin/denuncias/{id}`.
3. Toda decisão e ação de fonte é registrada em `audit_log`.

## 3. Configuração de ambiente

| Variável | Padrão | Observação |
|---|---|---|
| `APP_ENV` | `development` | `production` ativa validação de segredo |
| `CORS_ORIGINS` | localhost em dev | lista separada por vírgula; vazio bloqueia CORS |
| `REQUIRE_EMAIL_VERIFICATION` | `false` | em produção deve ser `true` |
| `MFA_ISSUER` | `Folheia` | nome exibido no autenticador |
| `RETENCAO_CONTA_EXCLUIDA_DIAS` | `30` | prazo antes da purga definitiva |
| `RETENCAO_AUDITORIA_DIAS` | `365` | retenção da trilha |
| `RATE_LIMIT_AUTH` | `30` | requisições por janela em `/auth/*` |
| `RATE_LIMIT_REGISTER` | `5` | cadastros por minuto (anti-Sybil) |
| `ENABLE_CHAOS_ENDPOINTS` | `false` | endpoint de caos só em ambiente controlado |

## 4. Migração

```bash
cd backend
python database/migrate_security.py --dry-run
python database/migrate_security.py
```

O script é idempotente e cria `consents`, `audit_log`, `book_sources`,
`moderation_reports`, as novas colunas de `users` e as fontes iniciais.

## 5. Pendências conhecidas

* TLS/HTTPS, ACM, KMS e criptografia em repouso (fora do recorte).
* Envio real de e-mail de verificação (hoje o token é devolvido apenas em
  ambiente de desenvolvimento).
* WAF/ALB/CloudTrail/GuardDuty dependem da camada de infraestrutura que ainda
  será provisionada.
* Topologia de sub-redes privadas + NAT: o script atual mantém a VPC de
  replicação e já impede endpoint público do RDS.
* Teste de failover Multi-AZ documentado deve ser executado em conta AWS real.
