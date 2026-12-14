import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import {
  ArrowRight,
  Barcode,
  BookOpen,
  BookOpenText,
  BookPlus,
  Building2,
  CalendarDays,
  Check,
  Clock,
  ExternalLink,
  FileText,
  LibraryBig,
  Search,
  ShoppingBag,
  Sparkles,
  Tag,
  User,
} from 'lucide-react';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import BookCover from '../components/BookCover';
import { useToast } from '../ui/useToast';

const CHAVE_RECENTES = 'folheia.buscas-recentes';

const SUGESTOES_INICIAIS = [
  { tipo: 'titulo', termo: 'Dom Casmurro' },
  { tipo: 'titulo', termo: 'Duna' },
  { tipo: 'titulo', termo: '1984' },
  { tipo: 'titulo', termo: 'O Pequeno Príncipe' },
  { tipo: 'autor', termo: 'Machado de Assis' },
];

const FORMATADOR_MOEDA = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'BRL',
});

function formatarData(valor) {
  return valor ? valor.split('-').reverse().join('/') : 'Não informado';
}

function formatarPreco(valor) {
  return Number.isFinite(Number(valor))
    ? FORMATADOR_MOEDA.format(Number(valor))
    : 'Consulte';
}

function linkSeguro(link) {
  return typeof link === 'string' && /^https?:\/\//i.test(link);
}

function lerRecentes() {
  try {
    const dados = JSON.parse(localStorage.getItem(CHAVE_RECENTES) || '[]');
    return Array.isArray(dados) ? dados.slice(0, 6) : [];
  } catch {
    return [];
  }
}

function salvarRecentesLista(atuais, novoItem) {
  const semDuplicado = atuais.filter(
    (atual) =>
      !(
        atual.tipo === novoItem.tipo &&
        atual.termo.toLowerCase() === novoItem.termo.toLowerCase()
      ),
  );
  const atualizados = [novoItem, ...semDuplicado].slice(0, 6);
  try {
    localStorage.setItem(CHAVE_RECENTES, JSON.stringify(atualizados));
  } catch {
    /* armazenamento indisponível */
  }
  return atualizados;
}

function Home() {
  const { autenticado, token, logout } = useAuth();
  const { notificar } = useToast();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const tipoParam = (searchParams.get('tipo') || 'titulo').toLowerCase();
  const tipoAtivo = ['titulo', 'autor', 'isbn'].includes(tipoParam)
    ? tipoParam
    : 'titulo';
  const termoAtivo = (searchParams.get('termo') || '').trim();
  const chaveBusca = termoAtivo ? `${tipoAtivo}:${termoAtivo}` : '';

  const [estadoBusca, setEstadoBusca] = useState({
    chave: '',
    dados: null,
    erro: '',
  });
  const [recentes, setRecentes] = useState(lerRecentes);

  const [acaoBib, setAcaoBib] = useState({
    chave: '',
    adicionando: false,
    adicionado: false,
    mensagem: null,
  });
  const [estadoOfertas, setEstadoOfertas] = useState({
    chave: '',
    carregando: false,
    lista: null,
    erro: '',
  });

  useEffect(() => {
    if (!chaveBusca) {
      return undefined;
    }

    let cancelado = false;

    api
      .buscarLivros({ tipo: tipoAtivo, termo: termoAtivo })
      .then((resultado) => {
        if (cancelado) return;
        setEstadoBusca({ chave: chaveBusca, dados: resultado, erro: '' });
        setRecentes((atuais) =>
          salvarRecentesLista(atuais, {
            tipo: tipoAtivo,
            termo: termoAtivo,
            titulo: resultado.titulo,
          }),
        );
      })
      .catch((falha) => {
        if (cancelado) return;
        if (falha.status === 401) {
          logout();
        }
        setEstadoBusca({
          chave: chaveBusca,
          dados: null,
          erro: falha.message || 'Nenhuma obra encontrada.',
        });
      });

    return () => {
      cancelado = true;
    };
  }, [chaveBusca, tipoAtivo, termoAtivo, logout]);

  const carregando = Boolean(chaveBusca && estadoBusca.chave !== chaveBusca);
  const dadosLivro =
    chaveBusca && estadoBusca.chave === chaveBusca ? estadoBusca.dados : null;
  const erro =
    chaveBusca && estadoBusca.chave === chaveBusca ? estadoBusca.erro : '';

  const adicionando = acaoBib.chave === chaveBusca && acaoBib.adicionando;
  const adicionado = acaoBib.chave === chaveBusca && acaoBib.adicionado;
  const mensagemBiblioteca =
    acaoBib.chave === chaveBusca ? acaoBib.mensagem : null;

  const carregandoOfertas =
    estadoOfertas.chave === chaveBusca && estadoOfertas.carregando;
  const ofertas =
    estadoOfertas.chave === chaveBusca ? estadoOfertas.lista : null;
  const erroOfertas =
    estadoOfertas.chave === chaveBusca ? estadoOfertas.erro : '';

  const pesquisar = (tipo, termo) => {
    const limpo = (termo || '').trim();
    if (!limpo) return;
    setSearchParams({ tipo, termo: limpo });
  };

  const limparRecentes = () => {
    setRecentes([]);
    try {
      localStorage.removeItem(CHAVE_RECENTES);
    } catch {
      /* armazenamento indisponível */
    }
  };

  const adicionarNaBiblioteca = async () => {
    if (!autenticado) {
      notificar('Entre na sua conta para montar sua biblioteca.', 'info');
      navigate('/login', { state: { from: '/' } });
      return;
    }

    setAcaoBib({
      chave: chaveBusca,
      adicionando: true,
      adicionado: false,
      mensagem: null,
    });

    try {
      await api.adicionarLivro(token, { isbn: dadosLivro.isbn });
      setAcaoBib({
        chave: chaveBusca,
        adicionando: false,
        adicionado: true,
        mensagem: {
          tipo: 'success',
          texto: 'Obra adicionada à sua biblioteca.',
        },
      });
      notificar('Obra adicionada à sua biblioteca.', 'success');
    } catch (falha) {
      if (falha.status === 401) {
        logout();
        navigate('/login', { state: { from: '/' } });
        return;
      }

      const tipo = falha.status === 409 ? 'info' : 'error';
      setAcaoBib({
        chave: chaveBusca,
        adicionando: false,
        adicionado: falha.status === 409,
        mensagem: { tipo, texto: falha.message },
      });
      notificar(falha.message, tipo);
    }
  };

  const compararOfertas = async () => {
    if (!autenticado) {
      notificar('Entre na sua conta para consultar ofertas ao vivo.', 'info');
      navigate('/login', { state: { from: '/' } });
      return;
    }

    setEstadoOfertas({
      chave: chaveBusca,
      carregando: true,
      lista: null,
      erro: '',
    });

    try {
      const resposta = await api.buscarPrecos(token, {
        tipo: 'titulo',
        termo: dadosLivro.titulo,
      });

      const lista = [...(resposta?.ofertas || [])].sort(
        (a, b) => Number(a.preco) - Number(b.preco),
      );

      setEstadoOfertas({
        chave: chaveBusca,
        carregando: false,
        lista,
        erro: '',
      });
    } catch (falha) {
      if (falha.status === 401) {
        logout();
        navigate('/login', { state: { from: '/' } });
        return;
      }
      setEstadoOfertas({
        chave: chaveBusca,
        carregando: false,
        lista: null,
        erro: falha.message,
      });
    }
  };

  const metadados = dadosLivro
    ? [
        {
          icone: Barcode,
          rotulo: 'ISBN',
          valor: dadosLivro.isbn || 'Não informado',
        },
        {
          icone: CalendarDays,
          rotulo: 'Publicação',
          valor: formatarData(dadosLivro.data_publicacao),
        },
        {
          icone: BookOpen,
          rotulo: 'Formato',
          valor: dadosLivro.formato || 'Não informado',
        },
        {
          icone: FileText,
          rotulo: 'Páginas',
          valor: dadosLivro.num_paginas || 'Não informado',
        },
        {
          icone: Building2,
          rotulo: 'Editora',
          valor: dadosLivro.editora || 'Não informada',
        },
        {
          icone: User,
          rotulo: 'Autor',
          valor: dadosLivro.autor || 'Não informado',
        },
      ]
    : [];

  const menorPreco =
    ofertas && ofertas.length > 0
      ? Math.min(...ofertas.map((oferta) => Number(oferta.preco)))
      : null;

  return (
    <div className="home home--compact">
      {/* Faixa compacta de contexto e buscas recentes */}
      {(chaveBusca || recentes.length > 0) && (
        <div className="context-strip">
          {chaveBusca ? (
            <div className="context-strip__summary">
              <Search size={14} aria-hidden="true" />
              <span>
                Resultados no catálogo para <strong>“{termoAtivo}”</strong>{' '}
                <em>({tipoAtivo})</em>
              </span>
              <button
                type="button"
                className="context-strip__clear"
                onClick={() => setSearchParams({})}
              >
                Limpar busca
              </button>
            </div>
          ) : (
            <div className="context-strip__summary">
              <Clock size={14} aria-hidden="true" />
              <span>Continue de onde parou:</span>
            </div>
          )}

          {recentes.length > 0 && (
            <div className="context-strip__chips">
              {recentes.map((item) => (
                <button
                  key={`${item.tipo}-${item.termo}`}
                  type="button"
                  className="strip-chip"
                  onClick={() => pesquisar(item.tipo, item.termo)}
                >
                  {item.titulo || item.termo}
                </button>
              ))}
              <button
                type="button"
                className="strip-chip strip-chip--clear"
                onClick={limparRecentes}
              >
                limpar
              </button>
            </div>
          )}
        </div>
      )}

      <div className="results">
        {erro && (
          <div className="alert alert--error" role="alert">
            {erro}
          </div>
        )}

        {carregando && (
          <>
            <div className="skeleton-result" aria-hidden="true">
              <div className="skeleton skeleton-cover" />
              <div>
                <div className="skeleton skeleton--title" />
                <div className="skeleton skeleton--text short" />
                <div className="skeleton-meta">
                  {Array.from({ length: 6 }).map((_, indice) => (
                    <div className="skeleton skeleton-block" key={indice} />
                  ))}
                </div>
              </div>
            </div>
            <p className="sr-only" role="status">
              Buscando dados da obra...
            </p>
          </>
        )}

        {!carregando && dadosLivro && (
          <>
            <article className="result-card">
              <BookCover
                className="result-card__cover"
                titulo={dadosLivro.titulo}
                autor={dadosLivro.autor}
                imageUrl={dadosLivro.images_url}
              />

              <div className="result-card__body">
                <div className="result-card__head">
                  <div>
                    <span className="result-card__eyebrow">Catálogo oficial</span>
                    <h1 className="result-card__title">{dadosLivro.titulo}</h1>
                    {dadosLivro.autor && (
                      <p className="result-card__author">por {dadosLivro.autor}</p>
                    )}
                  </div>
                </div>

                <div className="result-card__divider" />

                <dl className="meta-grid">
                  {metadados.map(({ icone: Icone, rotulo, valor }) => (
                    <div className="meta-item" key={rotulo}>
                      <span className="meta-item__icon" aria-hidden="true">
                        <Icone />
                      </span>
                      <div>
                        <dt className="meta-item__label">{rotulo}</dt>
                        <dd className="meta-item__value">{valor}</dd>
                      </div>
                    </div>
                  ))}
                </dl>

                {mensagemBiblioteca && (
                  <div
                    className={`alert alert--${mensagemBiblioteca.tipo} result-card__alert`}
                    role="status"
                  >
                    {mensagemBiblioteca.texto}
                  </div>
                )}

                <div className="result-card__actions">
                  <button
                    type="button"
                    className="btn btn--primary btn--compact"
                    onClick={adicionarNaBiblioteca}
                    disabled={adicionando || adicionado}
                  >
                    {adicionando ? (
                      <span className="btn__spinner" aria-hidden="true" />
                    ) : adicionado ? (
                      <Check aria-hidden="true" />
                    ) : (
                      <BookPlus aria-hidden="true" />
                    )}
                    {adicionando
                      ? 'Adicionando...'
                      : adicionado
                        ? 'Na sua biblioteca'
                        : 'Adicionar à biblioteca'}
                  </button>

                  <button
                    type="button"
                    className="btn btn--outline btn--compact"
                    onClick={compararOfertas}
                    disabled={carregandoOfertas}
                  >
                    {carregandoOfertas ? (
                      <span className="btn__spinner" aria-hidden="true" />
                    ) : (
                      <Tag aria-hidden="true" />
                    )}
                    {carregandoOfertas ? 'Consultando lojas...' : 'Ver preços aqui'}
                  </button>

                  <Link
                    to={`/scraper?tipo=titulo&termo=${encodeURIComponent(dadosLivro.titulo)}`}
                    className="btn btn--ghost btn--compact"
                  >
                    <ShoppingBag size={14} aria-hidden="true" />
                    Comparar lado a lado
                  </Link>
                </div>
              </div>
            </article>

            {(carregandoOfertas || erroOfertas || ofertas) && (
              <section className="offers" aria-live="polite">
                <div className="offers__header">
                  <div>
                    <h3>Ofertas encontradas</h3>
                    <p>
                      Amazon e Mercado Livre para “{dadosLivro.titulo}”.
                    </p>
                  </div>
                  {ofertas && ofertas.length > 0 && (
                    <span className="badge badge--gold">
                      <Tag aria-hidden="true" />
                      {ofertas.length}{' '}
                      {ofertas.length === 1 ? 'oferta' : 'ofertas'}
                    </span>
                  )}
                </div>

                {carregandoOfertas && (
                  <div className="offer-list" aria-hidden="true">
                    {Array.from({ length: 3 }).map((_, indice) => (
                      <div className="skeleton skeleton--offer" key={indice} />
                    ))}
                  </div>
                )}

                {!carregandoOfertas && erroOfertas && (
                  <div className="alert alert--error" role="alert">
                    {erroOfertas}
                  </div>
                )}

                {!carregandoOfertas && ofertas && ofertas.length === 0 && (
                  <div className="alert alert--info">
                    Nenhuma oferta encontrada no momento para este título.
                  </div>
                )}

                {!carregandoOfertas && ofertas && ofertas.length > 0 && (
                  <div className="offer-list">
                    {ofertas.map((oferta, indice) => {
                      const melhor =
                        Number(oferta.preco) === Number(menorPreco);

                      return (
                        <div
                          className={`offer ${melhor ? 'offer--best' : ''}`}
                          key={`${oferta.loja}-${oferta.link}-${indice}`}
                        >
                          <div className="offer__store">
                            <span className="offer__logo" aria-hidden="true">
                              {(oferta.loja || '?').charAt(0).toUpperCase()}
                            </span>
                            <div>
                              <strong>{oferta.titulo || oferta.loja}</strong>
                              <span>
                                {oferta.loja}
                                {melhor ? ' • Menor preço' : ''}
                              </span>
                            </div>
                          </div>

                          {melhor && (
                            <span className="badge badge--gold">Menor preço</span>
                          )}

                          <span className="offer__price">
                            {formatarPreco(oferta.preco)}
                          </span>

                          {linkSeguro(oferta.link) ? (
                            <a
                              className="offer__link"
                              href={oferta.link}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Ver oferta
                              <ExternalLink aria-hidden="true" />
                            </a>
                          ) : (
                            <span className="offer__link offer__link--disabled">
                              Indisponível
                            </span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>
            )}
          </>
        )}

        {!carregando && !dadosLivro && !erro && (
          <div className="home-discovery">
            <section className="compact-banner">
              <div className="compact-banner__text">
                <span className="compact-banner__eyebrow">
                  <Sparkles size={12} aria-hidden="true" />
                  Catálogo + Comparador + Leitor
                </span>
                <h1>Encontre livros, compare preços e leia no navegador.</h1>
                <p>
                  Use a barra de busca no topo (atalho <kbd>/</kbd>) com sugestões
                  instantâneas ou escolha um título abaixo para começar.
                </p>
              </div>

              <div className="compact-banner__chips">
                {SUGESTOES_INICIAIS.map((item) => (
                  <button
                    key={`${item.tipo}-${item.termo}`}
                    type="button"
                    className="banner-chip"
                    onClick={() => pesquisar(item.tipo, item.termo)}
                  >
                    <Search size={12} aria-hidden="true" />
                    {item.termo}
                  </button>
                ))}
              </div>
            </section>

            <div className="quick-cards">
              <Link to="/scraper" className="quick-card">
                <span className="quick-card__icon" aria-hidden="true">
                  <ShoppingBag size={18} />
                </span>
                <div className="quick-card__body">
                  <h3>Comparar Preços</h3>
                  <p>Amazon e Mercado Livre lado a lado com filtro de relevância.</p>
                </div>
                <ArrowRight size={15} className="quick-card__arrow" aria-hidden="true" />
              </Link>

              <Link to="/leitor" className="quick-card">
                <span className="quick-card__icon" aria-hidden="true">
                  <BookOpenText size={18} />
                </span>
                <div className="quick-card__body">
                  <h3>Leitor de eBook</h3>
                  <p>Leia arquivos .EPUB ou a amostra de Duna com tema sépia e escuro.</p>
                </div>
                <ArrowRight size={15} className="quick-card__arrow" aria-hidden="true" />
              </Link>

              <Link to="/biblioteca" className="quick-card">
                <span className="quick-card__icon" aria-hidden="true">
                  <LibraryBig size={18} />
                </span>
                <div className="quick-card__body">
                  <h3>Minha Biblioteca</h3>
                  <p>Guarde obras do catálogo ou cadastre suas próprias edições.</p>
                </div>
                <ArrowRight size={15} className="quick-card__arrow" aria-hidden="true" />
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default Home;
