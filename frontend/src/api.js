const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(mensagem, status) {
    super(mensagem);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function request(path, { method = 'GET', body, token, responseType, retries, signal } = {}) {
  const headers = { Accept: 'application/json' };

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let response;
  const STATUS_TRANSITORIOS = new Set([502, 503, 504]);
  const esperar = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const maxTentativas = retries ?? (method === 'GET' ? 3 : 1);
  for (let tentativa = 1; tentativa <= maxTentativas; tentativa++) {
      try {
        response = await fetch(`${API_BASE_URL}${path}`, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
          signal,
        });

        if (STATUS_TRANSITORIOS.has(response.status) && tentativa < maxTentativas) {
          const atraso = 500 * 2 ** (tentativa - 1) + Math.random() * 200;
          await esperar(atraso);
          continue;
        }
        break;
      } catch (erro) {
        if (erro?.name === 'AbortError' || signal?.aborted) {
          throw erro;
        }
        if (tentativa < maxTentativas) {
          const atraso = 500 * 2 ** (tentativa - 1) + Math.random() * 200;
          await esperar(atraso);
          continue;
        }
        throw new ApiError(
          'Não foi possível conectar ao servidor. Verifique se a API está em execução.',
          0,
        );
      }
    }

  if (response.status === 204) {
    return null;
  }

  if (!response.ok) {
    const textoErro = await response.text();
    let dadosErro = null;

    if (textoErro) {
      try {
        dadosErro = JSON.parse(textoErro);
      } catch {
        dadosErro = textoErro;
      }
    }

    const detalhe = typeof dadosErro === 'string' ? dadosErro : dadosErro?.detail;
    const mensagem = Array.isArray(detalhe)
      ? detalhe.map((item) => item?.msg ?? String(item)).join(' ')
      : detalhe || `Erro ${response.status} ao chamar a API.`;

    throw new ApiError(mensagem, response.status);
  }

  if (responseType === 'blob') {
    return response.blob();
  }

  if (responseType === 'text') {
    return response.text();
  }

  const texto = await response.text();
  let dados = null;

  if (texto) {
    try {
      dados = JSON.parse(texto);
    } catch {
      dados = texto;
    }
  }

  if (!response.ok) {
    const detalhe = typeof dados === 'string' ? dados : dados?.detail;
    const mensagem = Array.isArray(detalhe)
      ? detalhe.map((item) => item?.msg ?? String(item)).join(' ')
      : detalhe || `Erro ${response.status} ao chamar a API.`;

    throw new ApiError(mensagem, response.status);
  }

  return dados;
}

export const api = {
  baseUrl: API_BASE_URL,

  login: (email, senha) =>
    request('/auth/login', { method: 'POST', body: { email, senha } }),

  cadastrar: (nome, email, senha, consentimentoAlertas = false) =>
    request('/auth/register', {
      method: 'POST',
      body: {
        nome,
        email,
        senha,
        consentimento_alertas: Boolean(consentimentoAlertas),
      },
    }),

  buscarLivros: ({ tipo, termo }) =>
    request(
      `/buscar-livros?tipo=${encodeURIComponent(tipo)}&termo=${encodeURIComponent(termo)}`,
    ),

  sugerirLivros: ({ tipo = 'titulo', termo, limite = 8 } = {}, { signal } = {}) => {
    const params = new URLSearchParams({
      tipo,
      termo,
      limite: String(limite),
    });
    return request(`/sugestoes-livros?${params.toString()}`, {
      retries: 1,
      signal,
    });
  },

  buscarPrecos: (token, { tipo = 'titulo', termo } = {}) => {
    const params = new URLSearchParams({ tipo, termo });
    return request(`/buscar-precos?${params.toString()}`, {
      token,
      retries: 1,
    });
  },

  listarBiblioteca: (token, { page = 1, limit = 20, q = '' } = {}) => {
    const params = new URLSearchParams({
      page: String(page),
      limit: String(limit),
    });

    if (q && q.trim()) {
      params.set('q', q.trim());
    }

    return request(`/biblioteca?${params.toString()}`, { token });
  },

  listarEdicoesProprias: (token, { page = 1, limit = 20 } = {}) =>
    request(
      `/biblioteca/edicoes-proprias?page=${page}&limit=${limit}`,
      { token },
    ),

  adicionarLivro: (token, payload) =>
    request('/biblioteca/livros', { method: 'POST', body: payload, token }),

  criarEdicaoPropria: (token, payload) =>
    request('/biblioteca/edicoes-proprias', {
      method: 'POST',
      body: payload,
      token,
    }),

  removerItem: (token, itemId) =>
    request(`/biblioteca/itens/${itemId}`, { method: 'DELETE', token }),

  verificarMfa: (mfaToken, codigo) =>
    request('/auth/mfa/verify', {
      method: 'POST',
      body: { mfa_token: mfaToken, codigo },
    }),

  configurarMfa: (token) =>
    request('/auth/mfa/setup', { method: 'POST', token }),

  habilitarMfa: (token, codigo) =>
    request('/auth/mfa/enable', { method: 'POST', body: { codigo }, token }),

  desabilitarMfa: (token, codigo) =>
    request('/auth/mfa/disable', { method: 'POST', body: { codigo }, token }),

  logout: (token) =>
    request('/auth/logout', { method: 'POST', token }),

  meuPerfil: (token) => request('/perfil', { token }),

  atualizarPerfil: (token, payload) =>
    request('/perfil', { method: 'PATCH', body: payload, token }),

  listarConsentimentos: (token) =>
    request('/perfil/consentimentos', { token }),

  atualizarConsentimentos: (token, consentimentos) =>
    request('/perfil/consentimentos', {
      method: 'PUT',
      body: { consentimentos },
      token,
    }),

  exportarDados: (token, formato = 'json') =>
    request(`/perfil/exportar?formato=${formato}`, {
      token,
      responseType: formato === 'csv' ? 'text' : undefined,
    }),

  excluirConta: (token, senha) =>
    request('/perfil', {
      method: 'DELETE',
      body: { confirmacao: 'EXCLUIR', senha },
      token,
    }),

  denunciar: (token, payload) =>
    request('/denuncias', { method: 'POST', body: payload, token }),

  // ------------------------- Administração -------------------------
  adminTelemetria: (token) =>
    request('/admin/telemetria/redis', { token }),

  adminLimparFila: (token) =>
    request('/admin/limpar-fila', { method: 'POST', token }),

  adminExcluirChave: (token, chave) =>
    request(`/admin/chaves/${encodeURIComponent(chave)}`, {
      method: 'DELETE',
      token,
    }),

  adminListarFontes: (token) =>
    request('/admin/fontes', { token }),

  adminCriarFonte: (token, payload) =>
    request('/admin/fontes', { method: 'POST', body: payload, token }),

  adminAtualizarFonte: (token, id, payload) =>
    request(`/admin/fontes/${id}`, { method: 'PUT', body: payload, token }),

  adminRemoverFonte: (token, id) =>
    request(`/admin/fontes/${id}`, { method: 'DELETE', token }),

  adminListarDenuncias: (token, status) =>
    request(
      `/admin/denuncias${status ? `?status=${encodeURIComponent(status)}` : ''}`,
      { token },
    ),

  adminResolverDenuncia: (token, id, payload) =>
    request(`/admin/denuncias/${id}`, {
      method: 'PATCH',
      body: payload,
      token,
    }),

  adminAuditoria: (token, { limite = 100, acao = '' } = {}) => {
    const params = new URLSearchParams({ limite: String(limite) });
    if (acao) params.set('acao', acao);
    return request(`/admin/auditoria?${params.toString()}`, { token });
  },
};
