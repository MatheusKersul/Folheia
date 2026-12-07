import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { Link } from 'react-router-dom';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import { useToast } from '../ui/useToast';
import '../AdminDashboard.css';

const FORM_INICIAL = {
  nome: '',
  base_url: '',
  prioridade: 100,
  ativo: true,
};

function AdminFontes() {
  const { token } = useAuth();
  const { notificar } = useToast();
  const [fontes, setFontes] = useState([]);
  const [form, setForm] = useState(FORM_INICIAL);
  const [carregando, setCarregando] = useState(true);
  const [salvando, setSalvando] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setCarregando(true);
      const dados = await api.adminListarFontes(token);
      setFontes(dados.fontes || []);
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setCarregando(false);
    }
  }, [token, notificar]);

  useEffect(() => {
    carregar();
  }, [carregar]);

  const criar = async (evento) => {
    evento.preventDefault();
    if (!form.nome.trim()) {
      notificar('Informe o nome da fonte.', 'error');
      return;
    }

    setSalvando(true);
    try {
      await api.adminCriarFonte(token, {
        nome: form.nome.trim(),
        base_url: form.base_url.trim() || null,
        prioridade: Number(form.prioridade) || 100,
        ativo: form.ativo,
      });
      setForm(FORM_INICIAL);
      await carregar();
      notificar('Fonte cadastrada.', 'success');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setSalvando(false);
    }
  };

  const alternarAtivo = async (fonte) => {
    try {
      await api.adminAtualizarFonte(token, fonte.id, { ativo: !fonte.ativo });
      await carregar();
    } catch (falha) {
      notificar(falha.message, 'error');
    }
  };

  const remover = async (fonte) => {
    if (!window.confirm(`Remover a fonte "${fonte.nome}"?`)) return;
    try {
      await api.adminRemoverFonte(token, fonte.id);
      await carregar();
      notificar('Fonte removida.', 'info');
    } catch (falha) {
      notificar(falha.message, 'error');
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
          <p>Fontes de livrarias e prioridade de coleta de preços</p>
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
              <h2>Cadastrar fonte</h2>
              <p>Adicione um marketplace ou livraria ao catálogo de coleta.</p>
            </div>
          </div>

          <form className="admin-form" onSubmit={criar}>
            <div className="admin-form__grid">
              <label>
                Nome
                <input
                  value={form.nome}
                  onChange={(evento) => setForm({ ...form, nome: evento.target.value })}
                  placeholder="Ex.: Livraria Cultura"
                  maxLength={120}
                  required
                />
              </label>
              <label>
                URL base
                <input
                  value={form.base_url}
                  onChange={(evento) => setForm({ ...form, base_url: evento.target.value })}
                  placeholder="https://..."
                  maxLength={500}
                />
              </label>
              <label>
                Prioridade
                <input
                  type="number"
                  min={0}
                  max={10000}
                  value={form.prioridade}
                  onChange={(evento) =>
                    setForm({ ...form, prioridade: evento.target.value })
                  }
                />
              </label>
              <label className="admin-form__check">
                <input
                  type="checkbox"
                  checked={form.ativo}
                  onChange={(evento) => setForm({ ...form, ativo: evento.target.checked })}
                />
                Ativa
              </label>
            </div>
            <button type="submit" className="btn btn--primary" disabled={salvando}>
              <Plus size={16} />
              {salvando ? 'Salvando...' : 'Adicionar fonte'}
            </button>
          </form>
        </section>

        <section className="admin-section-card">
          <div className="section-title">
            <div>
              <h2>Fontes cadastradas ({fontes.length})</h2>
              <p>Prioridade menor significa coleta antes.</p>
            </div>
            <button type="button" className="btn-refresh" onClick={carregar}>
              <RefreshCw size={14} />
              Atualizar
            </button>
          </div>

          <div style={{ overflowX: 'auto' }}>
            <table className="admin-table">
              <thead>
                <tr>
                  <th>Nome</th>
                  <th>URL</th>
                  <th>Prioridade</th>
                  <th>Status</th>
                  <th>Ações</th>
                </tr>
              </thead>
              <tbody>
                {carregando ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: 24 }}>
                      Carregando fontes...
                    </td>
                  </tr>
                ) : fontes.length === 0 ? (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: 24 }}>
                      Nenhuma fonte cadastrada.
                    </td>
                  </tr>
                ) : (
                  fontes.map((fonte) => (
                    <tr key={fonte.id}>
                      <td><strong>{fonte.nome}</strong></td>
                      <td>{fonte.base_url || '—'}</td>
                      <td>{fonte.prioridade}</td>
                      <td>
                        <span className={`badge-tag ${fonte.ativo ? 'badge-green' : 'badge-gray'}`}>
                          {fonte.ativo ? 'Ativa' : 'Inativa'}
                        </span>
                      </td>
                      <td>
                        <div className="admin-row-actions">
                          <button
                            type="button"
                            className="btn btn--ghost"
                            onClick={() => alternarAtivo(fonte)}
                          >
                            {fonte.ativo ? 'Desativar' : 'Ativar'}
                          </button>
                          <button
                            type="button"
                            className="btn btn--danger"
                            onClick={() => remover(fonte)}
                            title="Remover fonte"
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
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

export default AdminFontes;
