import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  Barcode,
  BookOpen,
  ExternalLink,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Tag,
  Zap,
} from 'lucide-react';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import BookCover from '../components/BookCover';
import HeaderDecoration from '../HeaderDecoration';
import { useToast } from '../ui/useToast';

const TIPOS_BUSCA = [
  {
    valor: 'titulo',
    rotulo: 'Título',
    icone: BookOpen,
    placeholder: 'Ex.: Dom Casmurro',
  },
  {
    valor: 'isbn',
    rotulo: 'ISBN',
    icone: Barcode,
    placeholder: 'Ex.: 9788594540188',
  },
];

const CHAVE_RECENTES = 'folheia.scraper-amazon.recentes';

const FORMATADOR_MOEDA = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'BRL',
});

function formatarPreco(valor) {
  const numero = Number(valor);
  return Number.isFinite(numero) && numero > 0
    ? FORMATADOR_MOEDA.format(numero)
    : 'Consulte no anúncio';
}

function linkSeguro(link) {
  return typeof link === 'string' && /^https?:\/\//i.test(link.trim());
}

function lerRecentes() {
  try {
    const dados = JSON.parse(localStorage.getItem(CHAVE_RECENTES) || '[]');
    return Array.isArray(dados) ? dados.slice(0, 5) : [];
  } catch {
    return [];
  }
}

function ScraperAmazon() {
  const { token, logout } = useAuth();
  const { notificar } = useToast();
  const navigate = useNavigate();

  const [tipoBusca, setTipoBusca] = useState('titulo');
  const [termoBusca, setTermoBusca] = useState('');
  const [ultimoTermo, setUltimoTermo] = useState('');
  const [ultimoTipo, setUltimoTipo] = useState('titulo');
  const [ofertas, setOfertas] = useState(null);
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState('');
  const [recentes, setRecentes] = useState(lerRecentes);

  const entradaRef = useRef(null);
  const resultadosRef = useRef(null);

  const tipoAtual =
    TIPOS_BUSCA.find((item) => item.valor === tipoBusca) || TIPOS_BUSCA[0];

  const guardarRecente = (item) => {
    setRecentes((lista) => {
      const filtrada = lista.filter(
        (atual) =>
          !(
            atual.tipo === item.tipo &&
            atual.termo.toLowerCase() === item.termo.toLowerCase()
          ),
      );
      const proxima = [item, ...filtrada].slice(0, 5);
      localStorage.setItem(CHAVE_RECENTES, JSON.stringify(proxima));
      return proxima;
    });
  };

  const limparRecentes = () => {
    localStorage.removeItem(CHAVE_RECENTES);
    setRecentes([]);
  };

  const pesquisar = async (tipo, termoBruto) => {
    const termo = termoBruto.trim();

    if (!termo) {
      setErro('Digite um título ou ISBN-13 para consultar a Amazon.');
      entradaRef.current?.focus();
      return;
    }

    if (tipo === 'isbn') {
      const digitos = termo.replace(/[\s-]/g, '');
      if (!/^\d{13}$/.test(digitos)) {
        setErro(
          'Para busca por ISBN na Amazon, informe um ISBN-13 válido com 13 dígitos.',
        );
        entradaRef.current?.focus();
        return;
      }
    }

    setTipoBusca(tipo);
    setTermoBusca(termo);
    setCarregando(true);
    setErro('');
    setOfertas(null);

    try {
      const resposta = await api.buscarPrecos(token, { tipo, termo });
      const lista = [...(resposta?.ofertas || [])].sort(
        (a, b) => Number(a.preco || 0) - Number(b.preco || 0),
      );

      setOfertas(lista);
      setUltimoTermo(termo);
      setUltimoTipo(tipo);
      guardarRecente({ tipo, termo });

      if (window.matchMedia('(max-width: 920px)').matches) {
        window.setTimeout(() => {
          resultadosRef.current?.scrollIntoView({
            behavior: 'smooth',
            block: 'start',
          });
        }, 80);
      }
    } catch (falha) {
      if (falha.status === 401) {
        logout();
        notificar('Sua sessão expirou. Entre novamente para usar o scraper.', 'info');
        navigate('/login', { state: { from: '/scraper' } });
        return;
      }
      setErro(falha.message);
    } finally {
      setCarregando(false);
    }
  };

  const enviarBusca = (evento) => {
    evento.preventDefault();
    pesquisar(tipoBusca, termoBusca);
  };

  const precosValidos = (ofertas || [])
    .map((item) => Number(item.preco))
    .filter((valor) => Number.isFinite(valor) && valor > 0);
  const menorPreco =
    precosValidos.length > 0 ? Math.min(...precosValidos) : null;

  return (
    <div className="home">
      <section className="hero">
        <HeaderDecoration className="hero__decoration" />

        <div className="hero__content">
          <span className="eyebrow">
            <Sparkles aria-hidden="true" />
            Scraper Amazon em tempo real
          </span>

          <h1>
            Extraia ofertas direto da{' '}
            <span className="hero__highlight">Amazon</span>.
          </h1>

          <p className="hero__lead">
            Pesquise por título para comparar múltiplos anúncios ou por ISBN-13
            para consultar uma edição exata. Clique em qualquer card para abrir
            o anúncio original.
          </p>

          <form
            className={`hero__search ${carregando ? 'is-loading' : ''}`}
            onSubmit={enviarBusca}
            aria-busy={carregando}
          >
            <div
              className="search-tabs"
              role="tablist"
              aria-label="Tipo de busca no scraper"
            >
              {TIPOS_BUSCA.map(({ valor, rotulo, icone: Icone }) => (
                <button
                  key={valor}
                  type="button"
                  role="tab"
                  aria-selected={tipoBusca === valor}
                  className={`search-tab ${tipoBusca === valor ? 'is-active' : ''}`}
                  onClick={() => {
                    setTipoBusca(valor);
                    setErro('');
                    entradaRef.current?.focus();
                  }}
                >
                  <Icone aria-hidden="true" />
                  {rotulo}
                </button>
              ))}
            </div>

            <div className="search-box">
              <Search className="search-box__icon" aria-hidden="true" />
              <input
                ref={entradaRef}
                type={tipoBusca === 'isbn' ? 'search' : 'text'}
                className="search-box__input"
                placeholder={tipoAtual.placeholder}
                aria-label={`Raspar Amazon por ${tipoAtual.rotulo}`}
                inputMode={tipoBusca === 'isbn' ? 'numeric' : 'text'}
                value={termoBusca}
                onChange={(evento) => {
                  setTermoBusca(evento.target.value);
                  setErro('');
                }}
              />
              <button
                type="submit"
                className="search-box__submit"
                disabled={carregando}
              >
                {carregando ? 'Buscando...' : 'Buscar'}
                <ArrowRight aria-hidden="true" />
              </button>
            </div>

            <div className="hero__meta">
              <span>
                <ShieldCheck aria-hidden="true" />
                Acesso exclusivo para usuários logados
              </span>
              <span>
                <Zap aria-hidden="true" />
                Coleta ao vivo na Amazon Brasil
              </span>
              <span>
                <ExternalLink aria-hidden="true" />
                Link direto para o anúncio
              </span>
            </div>

            {recentes.length > 0 && (
              <div className="hero__recent">
                <span className="hero__recent-label">Buscas recentes:</span>

                {recentes.map((item) => (
                  <button
                    key={`${item.tipo}-${item.termo}`}
                    type="button"
                    className="recent-chip"
                    onClick={() => pesquisar(item.tipo, item.termo)}
                  >
                    <Search aria-hidden="true" />
                    {item.termo}
                  </button>
                ))}

                <button
                  type="button"
                  className="recent-clear"
                  onClick={limparRecentes}
                >
                  limpar
                </button>
              </div>
            )}
          </form>
        </div>
      </section>

      <div className="results" ref={resultadosRef}>
        {erro && (
          <div className="alert alert--error" role="alert">
            {erro}
          </div>
        )}

        {carregando && (
          <>
            <div className="alert alert--info" role="status">
              Consultando a Amazon ao vivo via scraper. Essa operação pode levar
              alguns segundos...
            </div>
            <div className="library-grid" aria-hidden="true">
              {Array.from({ length: 4 }).map((_, indice) => (
                <div className="skeleton-card" key={indice}>
                  <div className="skeleton skeleton-cover" />
                  <div className="skeleton-card__body">
                    <div className="skeleton skeleton--title" />
                    <div className="skeleton skeleton--text short" />
                    <div className="skeleton skeleton--text" />
                    <div className="skeleton skeleton--text" />
                  </div>
                </div>
              ))}
            </div>
          </>
        )}

        {!carregando && ofertas !== null && ofertas.length === 0 && (
          <div className="empty-hint" role="status">
            <span className="empty-hint__icon" aria-hidden="true">
              <ShoppingBag />
            </span>
            <div>
              <h2>Nenhum anúncio encontrado na Amazon</h2>
              <p>
                Não encontramos ofertas válidas em BRL para “{ultimoTermo}”.
                Tente outro título ou confira os 13 dígitos do ISBN.
              </p>
            </div>
          </div>
        )}

        {!carregando && ofertas && ofertas.length > 0 && (
          <section className="scraper-results" aria-live="polite">
            <div className="scraper-results__header">
              <div>
                <h2>
                  {ofertas.length === 1
                    ? '1 anúncio extraído da Amazon'
                    : `${ofertas.length} anúncios extraídos da Amazon`}
                </h2>
                <p>
                  Consulta por {ultimoTipo === 'isbn' ? 'ISBN' : 'título'} para
                  “{ultimoTermo}”. Clique em um card para ir direto ao anúncio.
                </p>
              </div>
              {menorPreco !== null && (
                <span className="badge badge--gold">
                  <Tag aria-hidden="true" />
                  A partir de {formatarPreco(menorPreco)}
                </span>
              )}
            </div>

            <div className="library-grid">
              {ofertas.map((oferta, indice) => {
                const tituloExibido = oferta.titulo || ultimoTermo;
                const temLink = linkSeguro(oferta.link);
                const ehMenorPreco =
                  ofertas.length > 1 &&
                  menorPreco !== null &&
                  Number(oferta.preco) === menorPreco;

                const conteudo = (
                  <>
                    <BookCover
                      className="library-card__cover"
                      size="sm"
                      titulo={tituloExibido}
                      autor={oferta.autor}
                      imageUrl={oferta.images_url}
                    />

                    <div className="library-card__body">
                      <div className="library-card__top">
                        <div>
                          <h3 className="library-card__title">
                            {tituloExibido}
                          </h3>
                          {oferta.autor && (
                            <p className="library-card__author">
                              {oferta.autor}
                            </p>
                          )}
                        </div>
                        <div className="scraper-card__price-box">
                          {ehMenorPreco && (
                            <span className="badge badge--gold">
                              Menor preço
                            </span>
                          )}
                          <span className="scraper-card__price">
                            {formatarPreco(oferta.preco)}
                          </span>
                        </div>
                      </div>

                      <dl className="library-card__meta">
                        <div>
                          <dt>
                            <ShoppingBag aria-hidden="true" />
                            Loja
                          </dt>
                          <dd>{oferta.loja || 'Amazon'}</dd>
                        </div>
                        <div>
                          <dt>
                            <Tag aria-hidden="true" />
                            Preço
                          </dt>
                          <dd>{formatarPreco(oferta.preco)}</dd>
                        </div>
                      </dl>

                      <div className="library-card__footer">
                        {temLink ? (
                          <span className="scraper-card__link">
                            Abrir anúncio na {oferta.loja || 'Amazon'}
                            <ExternalLink size={14} aria-hidden="true" />
                          </span>
                        ) : (
                          <span className="scraper-card__link scraper-card__link--muted">
                            Link do anúncio indisponível
                          </span>
                        )}
                      </div>
                    </div>
                  </>
                );

                if (temLink) {
                  return (
                    <a
                      key={`${oferta.link}-${indice}`}
                      href={oferta.link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="library-card library-card--clickable"
                      aria-label={`Abrir anúncio de ${tituloExibido} na Amazon`}
                    >
                      {conteudo}
                    </a>
                  );
                }

                return (
                  <article
                    key={`${tituloExibido}-${indice}`}
                    className="library-card"
                  >
                    {conteudo}
                  </article>
                );
              })}
            </div>
          </section>
        )}

        {!carregando && !erro && ofertas === null && (
          <div className="empty-hint">
            <span className="empty-hint__icon" aria-hidden="true">
              <ShoppingBag />
            </span>
            <div>
              <h2>Busque anúncios atualizados na Amazon</h2>
              <p>
                Escolha <strong>Título</strong> para coletar múltiplos anúncios
                disponíveis ou <strong>ISBN</strong> para consultar a página
                exata de uma edição. Ao clicar em qualquer resultado, você será
                levado direto ao anúncio.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default ScraperAmazon;
