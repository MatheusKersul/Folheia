import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Download,
  KeyRound,
  Save,
  ShieldCheck,
  ShieldOff,
  Trash2,
  UserRound,
} from 'lucide-react';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import { useToast } from '../ui/useToast';
import './Perfil.css';

const ROTULOS_CONSENTIMENTO = {
  privacidade: 'Tratamento necessário para manter minha conta e biblioteca',
  alertas_preco: 'Receber alertas de queda de preço por e-mail',
  comunicacoes_marketing: 'Receber novidades e comunicações de marketing',
};

function baixarArquivo(conteudo, nome, tipo) {
  const blob = new Blob([conteudo], { type: tipo });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = nome;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function Perfil() {
  const { token, usuario, atualizarUsuario, logout } = useAuth();
  const { notificar } = useToast();
  const navigate = useNavigate();

  const [perfil, setPerfil] = useState(null);
  const [nome, setNome] = useState('');
  const [email, setEmail] = useState('');
  const [carregando, setCarregando] = useState(true);
  const [salvando, setSalvando] = useState(false);
  const [erro, setErro] = useState('');

  const [mfaSetup, setMfaSetup] = useState(null);
  const [codigoMfa, setCodigoMfa] = useState('');
  const [processandoMfa, setProcessandoMfa] = useState(false);

  const [senhaExclusao, setSenhaExclusao] = useState('');
  const [confirmacaoExclusao, setConfirmacaoExclusao] = useState('');
  const [excluindo, setExcluindo] = useState(false);

  const carregarPerfil = useCallback(async () => {
    try {
      setCarregando(true);
      const dados = await api.meuPerfil(token);
      setPerfil(dados);
      setNome(dados.nome);
      setEmail(dados.email);
      setErro('');
    } catch (falha) {
      setErro(falha.message);
    } finally {
      setCarregando(false);
    }
  }, [token]);

  useEffect(() => {
    carregarPerfil();
  }, [carregarPerfil]);

  const salvarDados = async (evento) => {
    evento.preventDefault();
    setSalvando(true);
    setErro('');

    try {
      const atualizado = await api.atualizarPerfil(token, { nome, email });
      setPerfil(atualizado);
      atualizarUsuario({
        ...usuario,
        Nome: atualizado.nome,
        Email: atualizado.email,
        EmailVerificado: atualizado.email_verificado,
        MFAHabilitado: atualizado.mfa_habilitado,
      });
      notificar('Dados atualizados com sucesso.', 'success');
    } catch (falha) {
      setErro(falha.message);
    } finally {
      setSalvando(false);
    }
  };

  const alternarConsentimento = async (finalidade, concedido) => {
    try {
      await api.atualizarConsentimentos(token, { [finalidade]: concedido });
      await carregarPerfil();
      notificar('Preferência de privacidade atualizada.', 'success');
    } catch (falha) {
      notificar(falha.message, 'error');
    }
  };

  const exportar = async (formato) => {
    try {
      if (formato === 'csv') {
        const texto = await api.exportarDados(token, 'csv');
        baixarArquivo(texto, 'folheia-meus-dados.csv', 'text/csv;charset=utf-8');
      } else {
        const dados = await api.exportarDados(token, 'json');
        baixarArquivo(
          JSON.stringify(dados, null, 2),
          'folheia-meus-dados.json',
          'application/json',
        );
      }
      notificar('Exportação gerada. Verifique seus downloads.', 'success');
    } catch (falha) {
      notificar(falha.message, 'error');
    }
  };

  const iniciarMfa = async () => {
    setProcessandoMfa(true);
    try {
      const dados = await api.configurarMfa(token);
      setMfaSetup(dados);
      setCodigoMfa('');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setProcessandoMfa(false);
    }
  };

  const confirmarMfa = async (evento) => {
    evento.preventDefault();
    setProcessandoMfa(true);
    try {
      await api.habilitarMfa(token, codigoMfa);
      setMfaSetup(null);
      setCodigoMfa('');
      await carregarPerfil();
      atualizarUsuario({ ...usuario, MFAHabilitado: true });
      notificar('MFA habilitado com sucesso.', 'success');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setProcessandoMfa(false);
    }
  };

  const desabilitarMfa = async (evento) => {
    evento.preventDefault();
    setProcessandoMfa(true);
    try {
      await api.desabilitarMfa(token, codigoMfa);
      setCodigoMfa('');
      await carregarPerfil();
      atualizarUsuario({ ...usuario, MFAHabilitado: false });
      notificar('MFA desabilitado.', 'info');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setProcessandoMfa(false);
    }
  };

  const excluirConta = async (evento) => {
    evento.preventDefault();

    if (confirmacaoExclusao.trim().toUpperCase() !== 'EXCLUIR') {
      notificar('Digite EXCLUIR para confirmar.', 'error');
      return;
    }

    setExcluindo(true);
    try {
      await api.excluirConta(token, senhaExclusao);
      notificar('Conta excluída e dados anonimizados.', 'info');
      logout();
      navigate('/');
    } catch (falha) {
      notificar(falha.message, 'error');
    } finally {
      setExcluindo(false);
    }
  };

  if (carregando) {
    return (
      <div className="profile-page">
        <p className="profile-loading">Carregando seus dados...</p>
      </div>
    );
  }

  if (erro && !perfil) {
    return (
      <div className="profile-page">
        <div className="alert alert--error" role="alert">
          {erro}
        </div>
      </div>
    );
  }

  return (
    <div className="profile-page">
      <header className="profile-hero">
        <div>
          <span className="profile-eyebrow">Conta e privacidade</span>
          <h1>Meu perfil</h1>
          <p>
            Gerencie seus dados, consentimentos, segundo fator e portabilidade
            das informações.
          </p>
        </div>
        <div className="profile-hero__badges">
          <span className={`badge-tag ${perfil.email_verificado ? 'badge-green' : 'badge-gold'}`}>
            {perfil.email_verificado ? 'E-mail verificado' : 'E-mail pendente'}
          </span>
          <span className={`badge-tag ${perfil.mfa_habilitado ? 'badge-green' : 'badge-gray'}`}>
            MFA {perfil.mfa_habilitado ? 'ativo' : 'inativo'}
          </span>
        </div>
      </header>

      {erro && (
        <div className="alert alert--error" role="alert">
          {erro}
        </div>
      )}

      <section className="profile-card">
        <div className="profile-card__title">
          <UserRound aria-hidden="true" />
          <div>
            <h2>Dados pessoais</h2>
            <p>Você pode atualizar nome e e-mail a qualquer momento.</p>
          </div>
        </div>

        <form className="profile-form" onSubmit={salvarDados}>
          <div className="field">
            <label htmlFor="perfil-nome">Nome</label>
            <input
              id="perfil-nome"
              value={nome}
              onChange={(evento) => setNome(evento.target.value)}
              maxLength={255}
            />
          </div>
          <div className="field">
            <label htmlFor="perfil-email">E-mail</label>
            <input
              id="perfil-email"
              type="email"
              value={email}
              onChange={(evento) => setEmail(evento.target.value)}
              maxLength={255}
            />
          </div>
          <button type="submit" className="btn btn--primary" disabled={salvando}>
            <Save aria-hidden="true" />
            {salvando ? 'Salvando...' : 'Salvar alterações'}
          </button>
        </form>
      </section>

      <section className="profile-card">
        <div className="profile-card__title">
          <ShieldCheck aria-hidden="true" />
          <div>
            <h2>Verificação em duas etapas (MFA)</h2>
            <p>Proteja o acesso com um código TOTP do seu aplicativo autenticador.</p>
          </div>
        </div>

        {perfil.mfa_habilitado ? (
          <form className="profile-form profile-form--inline" onSubmit={desabilitarMfa}>
            <div className="field">
              <label htmlFor="perfil-mfa-desativar">Código atual para desativar</label>
              <input
                id="perfil-mfa-desativar"
                inputMode="numeric"
                maxLength={6}
                value={codigoMfa}
                onChange={(evento) =>
                  setCodigoMfa(evento.target.value.replace(/\D/g, ''))
                }
                placeholder="000000"
              />
            </div>
            <button type="submit" className="btn btn--ghost" disabled={processandoMfa}>
              <ShieldOff aria-hidden="true" />
              Desativar MFA
            </button>
          </form>
        ) : mfaSetup ? (
          <form className="profile-form" onSubmit={confirmarMfa}>
            <div className="profile-secret">
              <p>Cadastre este segredo no aplicativo autenticador:</p>
              <code>{mfaSetup.segredo}</code>
              <p className="profile-hint">
                Ou abra a URI: <code>{mfaSetup.otpauth_uri}</code>
              </p>
            </div>
            <div className="field">
              <label htmlFor="perfil-mfa-codigo">Código de 6 dígitos</label>
              <input
                id="perfil-mfa-codigo"
                inputMode="numeric"
                maxLength={6}
                value={codigoMfa}
                onChange={(evento) =>
                  setCodigoMfa(evento.target.value.replace(/\D/g, ''))
                }
                placeholder="000000"
                data-autofocus
              />
            </div>
            <button type="submit" className="btn btn--primary" disabled={processandoMfa}>
              <ShieldCheck aria-hidden="true" />
              Confirmar e ativar
            </button>
          </form>
        ) : (
          <button
            type="button"
            className="btn btn--primary"
            onClick={iniciarMfa}
            disabled={processandoMfa}
          >
            <KeyRound aria-hidden="true" />
            Configurar MFA
          </button>
        )}
      </section>

      <section className="profile-card">
        <div className="profile-card__title">
          <ShieldCheck aria-hidden="true" />
          <div>
            <h2>Consentimentos</h2>
            <p>Você pode revogar qualquer finalidade a qualquer momento.</p>
          </div>
        </div>

        <div className="profile-consents">
          {perfil.consentimentos.map((item) => (
            <label key={item.finalidade} className="profile-consent">
              <input
                type="checkbox"
                checked={item.concedido}
                onChange={(evento) =>
                  alternarConsentimento(item.finalidade, evento.target.checked)
                }
              />
              <span>
                {ROTULOS_CONSENTIMENTO[item.finalidade] || item.finalidade}
                <small>versão {item.versao_politica}</small>
              </span>
            </label>
          ))}
        </div>
      </section>

      <section className="profile-card">
        <div className="profile-card__title">
          <Download aria-hidden="true" />
          <div>
            <h2>Portabilidade dos dados</h2>
            <p>Baixe uma cópia completa dos seus dados pessoais.</p>
          </div>
        </div>
        <div className="profile-actions">
          <button type="button" className="btn btn--ghost" onClick={() => exportar('json')}>
            <Download aria-hidden="true" />
            Exportar JSON
          </button>
          <button type="button" className="btn btn--ghost" onClick={() => exportar('csv')}>
            <Download aria-hidden="true" />
            Exportar CSV
          </button>
        </div>
      </section>

      <section className="profile-card profile-card--danger">
        <div className="profile-card__title">
          <Trash2 aria-hidden="true" />
          <div>
            <h2>Excluir minha conta</h2>
            <p>
              Seus dados pessoais serão anonimizados e a conta ficará inativa
              imediatamente. A retenção mínima é de{' '}
              {import.meta.env.VITE_RETENCAO_DIAS || '30'} dias.
            </p>
          </div>
        </div>

        <form className="profile-form" onSubmit={excluirConta}>
          <div className="field">
            <label htmlFor="perfil-senha-exclusao">Senha atual</label>
            <input
              id="perfil-senha-exclusao"
              type="password"
              value={senhaExclusao}
              onChange={(evento) => setSenhaExclusao(evento.target.value)}
              autoComplete="current-password"
              required
            />
          </div>
          <div className="field">
            <label htmlFor="perfil-confirmacao">
              Digite <strong>EXCLUIR</strong> para confirmar
            </label>
            <input
              id="perfil-confirmacao"
              value={confirmacaoExclusao}
              onChange={(evento) => setConfirmacaoExclusao(evento.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn btn--danger" disabled={excluindo}>
            <Trash2 aria-hidden="true" />
            {excluindo ? 'Excluindo...' : 'Excluir conta definitivamente'}
          </button>
        </form>
      </section>
    </div>
  );
}

export default Perfil;
