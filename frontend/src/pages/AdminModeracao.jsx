import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, CheckCircle2, RefreshCw, ShieldAlert } from 'lucide-react';
import { Link } from 'react-router-dom';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import { useToast } from '../ui/useToast';
import '../AdminDashboard.css';

const FILTROS = ['aberto', 'em_analise', 'resolvido', 'rejeitado'];

function AdminModeracao() {
  const { token } = useAuth();
  const { notificar } = useToast();
  const [denuncias, setDenuncias] = useState([]);
  const [auditoria, setAuditoria] = useState([]);
  const [filtro, setFiltro] = useState('aberto');
  const [selecionada, setSelecionada] = useState(null);
  const [status, setStatus] = useState('resolvido');
  const [decisao, setDecisao] = useState('');
  const [carregando, setCarregando] = useState(true);
  const [salvando, setSalvando] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setCarregando(true);
      const [lista, logs] = await Promise.all([
        api.adminListarDenuncias(token, filtro || undefined),
        api.adminAuditoria(token, { limite: 20 }),
      ]);
      setDenuncias(lista.denuncias || []);
      setAuditoria(logs.registros || []);
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setCarregando(false);
    }
  }, [token, filtro, notificar]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  const selecionar = (denuncia) => {
    setSelecionada(denuncia);
    setStatus(denuncia.status === 'aberto' ? 'resolvido' : denuncia.status);
    setDecisao(denuncia.decisao || '');
  };

  const resolver = async (evento) => {
    evento.preventDefault();
    if (!selecionada) return;

    setSalvando(true);
    try {
      await api.adminResolverDenuncia(token, selecionada.id, { status, decisao });
      setSelecionada(null);
      setDecisao('');
      await carregar();
      notificar('Denúncia atualizada.', 'success');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setSalvando(false);
    }
  };

  return (
    <div className="admin-page">
      <header className="admin-header">
        <div className="admin-header-title">
          <h1>
            Folheia
            <span className="badge-adm">ADMIN</span>
          </h1>
          <p>Moderação do catálogo e trilha de auditoria</p>
        </div>
        <div className="admin-header-nav">
          <Link className="btn-voltar" to="/admin">
            <ArrowLeft size={16} />
            Voltar ao painel
          </Link>
        </div>
      </header>

      <main className="admin-container">
        <section className="admin-section-card">
          <div className="section-title">
            <div>
              <h2><ShieldAlert size={20} color="#fca311" /> Denúncias de catálogo</h2>
              <p>Analise preços incorretos, metadados e edições suspeitas.</p>
            </div>
            <button type="button" className="btn-refresh" onClick={carregar}>
              <RefreshCw size={14} />
              Atualizar
            </button>
          </div>

          <div className="keys-filter-bar">
            {FILTROS.map((item) => (
              <button
                key={item}
                type="button"
                className={`filter-chip ${filtro === item ? 'active' : ''}`}
                onClick={() => setFiltro(item)}
              >
                {item.replace('_', ' ')}
              </button>
            ))}
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="admin-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Entidade</th>
                  <th>Motivo</th>
                  <th>Status</th>
                  <th>Criada em</th>
                  <th>Ação</th>
                </tr>
              </thead>
              <tbody>
                {carregando ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: 24 }}>
                      Carregando denúncias...
                    </td>
                  </tr>
                ) : denuncias.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', padding: 24 }}>
                      Nenhuma denúncia neste filtro.
                    </td>
                  </tr>
                ) : (
                  denuncias.map((denuncia) => (
                    <tr key={denuncia.id}>
                      <td>#{denuncia.id}</td>
                      <td>{denuncia.entidade} #{denuncia.entidade_id}</td>
                      <td>
                        <strong>{denuncia.motivo}</strong>
                        {denuncia.descricao && (
                          <div style={{ color: '#64748b', fontSize: 12 }}>
                            {denuncia.descricao}
                          </div>
                        )}
                      </td>
                      <td>
                        <span className={`badge-tag ${denuncia.status === 'aberto' ? 'badge-gold' : denuncia.status === 'resolvido' ? 'badge-green' : 'badge-gray'}`}>
                          {denuncia.status}
                        </span>
                      </td>
                      <td>
                        {denuncia.criado_em
                          ? new Date(denuncia.criado_em).toLocaleString()
                          : '—'}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn btn--ghost"
                          onClick={() => selecionar(denuncia)}
                        >
                          Analisar
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        {selecionada && (
          <section className="admin-section-card">
            <div className="section-title">
              <div>
                <h2><CheckCircle2 size={20} color="#fca311" /> Resolver denúncia #{selecionada.id}</h2>
                <p>{selecionada.motivo} — {selecionada.entidade} #{selecionada.entidade_id}</p>
              </div>
            </div>

            <form className="admin-form" onSubmit={resolver}>
              <div className="admin-form__grid">
                <label>
                  Novo status
                  <select value={status} onChange={(evento) => setStatus(evento.target.value)}>
                    {FILTROS.map((item) => (
                      <option key={item} value={item}>{item}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Decisão / justificativa
                  <textarea
                    value={decisao}
                    onChange={(evento) => setDecisao(evento.target.value)}
                    rows={3}
                    maxLength={2000}
                    placeholder="Descreva a decisão tomada"
                  />
                </label>
              </div>
              <div className="admin-row-actions">
                <button type="submit" className="btn btn--primary" disabled={salvando}>
                  {salvando ? 'Salvando...' : 'Registrar decisão'}
                </button>
                <button
                  type="button"
                  className="btn btn--ghost"
                  onClick={() => setSelecionada(null)}
                >
                  Cancelar
                </button>
              </div>
            </form>
          </section>
        )}

        <section className="admin-section-card">
          <div className="section-title">
            <div>
              <h2>Últimas ações auditadas</h2>
              <p>Registro de operações sensíveis dos administradores e titulares.</p>
            </div>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Usuário</th>
                  <th>Ação</th>
                  <th>Entidade</th>
                  <th>IP</th>
                </tr>
              </thead>
              <tbody>
                {auditoria.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: 24 }}>
                      Nenhum registro de auditoria ainda.
                    </td>
                  </tr>
                ) : (
                  auditoria.map((registro) => (
                    <tr key={registro.id}>
                      <td>
                        {registro.criado_em
                          ? new Date(registro.criado_em).toLocaleString()
                          : '—'}
                      </td>
                      <td>{registro.id_usuario ?? '—'}</td>
                      <td><code>{registro.acao}</code></td>
                      <td>
                        {registro.entidade || '—'}
                        {registro.entidade_id ? ` #${registro.entidade_id}` : ''}
                      </td>
                      <td>{registro.ip || '—'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>
    </div>
  );
}

export default AdminModeracao;
