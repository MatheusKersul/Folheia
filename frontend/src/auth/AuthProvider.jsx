import { useCallback, useMemo, useState } from 'react';

import { api } from '../api';
import { AuthContext } from './context';

const TOKEN_KEY = 'folheia.token';
const USUARIO_KEY = 'folheia.usuario';

function lerUsuarioSalvo() {
  try {
    const bruto = localStorage.getItem(USUARIO_KEY);
    return bruto ? JSON.parse(bruto) : null;
  } catch {
    return null;
  }
}

function normalizarUsuario(usuario) {
  return {
    id: usuario?.id ?? null,
    nome: usuario?.Nome ?? usuario?.nome ?? '',
    email: usuario?.Email ?? usuario?.email ?? '',
    permissoes: usuario?.Permissoes ?? usuario?.permissoes ?? 'usuario',
    emailVerificado:
      usuario?.EmailVerificado ?? usuario?.email_verified ?? false,
    mfaHabilitado: usuario?.MFAHabilitado ?? usuario?.mfa_enabled ?? false,
  };
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY));
  const [usuario, setUsuario] = useState(lerUsuarioSalvo);

  const salvarSessao = useCallback((dadosUsuario) => {
    const normalizado = normalizarUsuario(dadosUsuario);

    localStorage.setItem(TOKEN_KEY, dadosUsuario.token);
    localStorage.setItem(USUARIO_KEY, JSON.stringify(normalizado));

    setToken(dadosUsuario.token);
    setUsuario(normalizado);

    return normalizado;
  }, []);

  const atualizarUsuario = useCallback((dadosUsuario) => {
    const normalizado = normalizarUsuario(dadosUsuario);
    localStorage.setItem(USUARIO_KEY, JSON.stringify(normalizado));
    setUsuario(normalizado);
    return normalizado;
  }, []);

  const login = useCallback(
    async (email, senha) => {
      const resposta = await api.login(email, senha);

      if (resposta?.mfa_required) {
        return { mfaRequired: true, mfaToken: resposta.mfa_token };
      }

      const dadosUsuario = resposta?.usuario;

      if (!dadosUsuario?.token) {
        throw new Error('Resposta de login inválida: token não recebido.');
      }

      return { mfaRequired: false, usuario: salvarSessao(dadosUsuario) };
    },
    [salvarSessao],
  );

  const verifyMfa = useCallback(
    async (mfaToken, codigo) => {
      const resposta = await api.verificarMfa(mfaToken, codigo);
      const dadosUsuario = resposta?.usuario;

      if (!dadosUsuario?.token) {
        throw new Error('Resposta de MFA inválida: token não recebido.');
      }

      return salvarSessao(dadosUsuario);
    },
    [salvarSessao],
  );

  const cadastrar = useCallback(
    async (nome, email, senha, consentimentoAlertas = false) => {
      await api.cadastrar(nome, email, senha, consentimentoAlertas);
      const resultado = await login(email, senha);

      if (resultado.mfaRequired) {
        return resultado;
      }

      return resultado.usuario;
    },
    [login],
  );

  const logout = useCallback(() => {
    if (token) {
      api.logout(token).catch(() => {});
    }

    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USUARIO_KEY);
    setToken(null);
    setUsuario(null);
  }, [token]);

  const valor = useMemo(
    () => ({
      token,
      usuario,
      autenticado: Boolean(token),
      login,
      verifyMfa,
      cadastrar,
      logout,
      atualizarUsuario,
    }),
    [token, usuario, login, verifyMfa, cadastrar, logout, atualizarUsuario],
  );

  return <AuthContext.Provider value={valor}>{children}</AuthContext.Provider>;
}
