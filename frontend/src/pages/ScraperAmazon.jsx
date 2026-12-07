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

const CONFIG_LOJAS = {
  amazon: {
    id: 'amazon',
    nome: 'Amazon',
    sigla: 'AZ',
    preposicao: 'na',
  },
  mercadolivre: {
    id: 'mercadolivre',
    nome: 'Mercado Livre',
    sigla: 'ML',
    preposicao: 'no',
  },
};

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

function extrairCapa(imagesUrl) {
  if (typeof imagesUrl === 'string') {
    return imagesUrl.trim();
  }
  if (Array.isArray(imagesUrl)) {
    const primeira = imagesUrl.find(
      (item) => typeof item === 'string' && item.trim().length > 0,
    );
    return primeira ? primeira.trim() : '';
  }
  return '';
}

function identificarLoja(oferta) {
  const loja = String(oferta?.loja || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toLowerCase();

  if (loja.includes('mercado')) {
    return 'mercadolivre';
  }
  if (loja.includes('amazon')) {
    return 'amazon';
  }

  const link = String(oferta?.link || '').toLowerCase();
  if (link.includes('mercadolivre') || link.includes('mercadolibre')) {
    return 'mercadolivre';
  }
  return 'amazon';
}

function obterMenorPreco(lista) {
  const precos = (lista || [])
    .map((item) => Number(item.preco))
    .filter((valor) => Number.isFinite(valor) && valor > 0);
  return precos.length > 0 ? Math.min(...precos) : null;
}

function lerRecentes() {
  try {
    const dados = JSON.parse(localStorage.getItem(CHAVE_RECENTES) || '[]');
    return Array.isArray(dados) ? dados.slice(0, 5) : [];
  } catch {
    return [];
  }
}

function ColunaLoja({
  lojaConfig,
  ofertas,
  ultimoTermo,
  ultimoTipo,
  menorPrecoGeral,
  comparandoDuasLojas,
}) {
  const menorPrecoLoja = obterMenorPreco(ofertas);
  const indisponivelPorIsbn =
    lojaConfig.id === 'mercadolivre' && ultimoTipo === 'isbn';

  const subtitulo = indisponivelPorIsbn
    ? 'Disponível apenas na busca por título'
    : ofertas.length === 0
      ? 'Nenhum anúncio encontrado'
      : ofertas.length === 1
        ? '1 anúncio encontrado'
        : `${ofertas.length} anúncios encontrados`;

  return (
    <section
      className={`scraper-column scraper-column--${lojaConfig.id}`}
      aria-label={`Ofertas ${lojaConfig.preposicao} ${lojaConfig.nome}`}
    >
      <header className="scraper-column__header">
        <div className="scraper-column__identity">
          <span className="scraper-column__badge" aria-hidden="true">
            {lojaConfig.sigla}
          </span>
          <div>
            <h3>{lojaConfig.nome}</h3>
            <p>{subtitulo}</p>
          </div>
        </div>

        {menorPrecoLoja !== null && (
          <span className="badge badge--gold">
            <Tag aria-hidden="true" />
            A partir de {formatarPreco(menorPrecoLoja)}
          </span>
        )}
      </header>

      {ofertas.length === 0 ? (
        <div className="scraper-column__empty" role="status">
          <span className="scraper-column__empty-icon" aria-hidden="true">
            <ShoppingBag />
          </span>
          {indisponivelPorIsbn ? (
            <>
              <h4>Busca por ISBN somente na Amazon</h4>
              <p>
                O scraper do Mercado Livre realiza buscas por título. Selecione
                a aba <strong>Título</strong> para comparar ofertas das duas
                lojas lado a lado.
              </p>
            </>
          ) : (
            <>
              <h4>
                Nenhum anúncio {lojaConfig.preposicao} {lojaConfig.nome}
              </h4>
              <p>
                Não encontramos ofertas válidas em BRL para “{ultimoTermo}”{' '}
                {lojaConfig.preposicao} {lojaConfig.nome}.
              </p>
            </>
          )}
        </div>
      ) : (
        <div className="scraper-column__list">
          {ofertas.map((oferta, indice) => {
            const tituloExibido = oferta.titulo || ultimoTermo;
            const temLink = linkSeguro(oferta.link);
            const precoNumerico = Number(oferta.preco);
            const ehMenorPrecoGeral =
              comparandoDuasLojas &&
              menorPrecoGeral !== null &&
              precoNumerico === menorPrecoGeral;
            const ehMenorNaLoja =
              !ehMenorPrecoGeral &&
              ofertas.length > 1 &&
              menorPrecoLoja !== null &&
              precoNumerico === menorPrecoLoja;

            const conteudo = (
              <>
                <BookCover
                  className="library-card__cover"
                  size="sm"
                  titulo={tituloExibido}
                  autor={oferta.autor}
                  imageUrl={extrairCapa(oferta.images_url)}
                />

                <div className="library-card__body">
                  <div className="library-card__top">
                    <div>
                      <h4 className="library-card__title">{tituloExibido}</h4>
                      {oferta.autor && (
                        <p className="library-card__author">{oferta.autor}</p>
                      )}
                    </div>
                    <div className="scraper-card__price-box">
                      {ehMenorPrecoGeral && (
                        <span className="badge badge--gold">Melhor preço</span>
                      )}
                      {ehMenorNaLoja && (
                        <span
                          className={`badge ${comparandoDuasLojas ? 'badge--blue' : 'badge--gold'}`}
                        >
                          {comparandoDuasLojas
                            ? 'Menor na loja'
                            : 'Menor preço'}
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
                      <dd>{oferta.loja || lojaConfig.nome}</dd>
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
                        Abrir anúncio {lojaConfig.preposicao}{' '}
                        {oferta.loja || lojaConfig.nome}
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
                  aria-label={`Abrir anúncio de ${tituloExibido} ${lojaConfig.preposicao} ${lojaConfig.nome}`}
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
      )}
    </section>
  );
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
      setErro('Digite um título ou ISBN-13 para consultar as lojas.');
      entradaRef.current?.focus();
      return;
    }

    if (tipo === 'isbn') {
      const digitos = termo.replace(/[\s-]/g, '');
      if (!/^\d{13}$/.test(digitos)) {
        setErro(
          'Para busca por ISBN, informe um ISBN-13 válido com 13 dígitos (consulta disponível na Amazon).',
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
        notificar(
          'Sua sessão expirou. Entre novamente para usar os scrapers.',
          'info',
        );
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

  const ofertasAmazon = (ofertas || []).filter(
    (item) => identificarLoja(item) === 'amazon',
  );
  const ofertasMercadoLivre = (ofertas || []).filter(
    (item) => identificarLoja(item) === 'mercadolivre',
  );
  const menorPrecoGeral = obterMenorPreco(ofertas);
  const comparandoDuasLojas =
    ofertasAmazon.length > 0 && ofertasMercadoLivre.length > 0;

  return (
    <div className="home">
      <section className="hero">
        <HeaderDecoration className="hero__decoration" />

        <div className="hero__content">
          <span className="eyebrow">
            <Sparkles aria-hidden="true" />
            Scrapers em tempo real
          </span>

          <h1>
            Compare ofertas da{' '}
            <span className="hero__highlight">Amazon</span> e do{' '}
            <span className="hero__highlight">Mercado Livre</span>.
          </h1>

          <p className="hero__lead">
            Pesquise por título para comparar anúncios da Amazon e do Mercado
            Livre lado a lado, ou por ISBN-13 para consultar uma edição exata na
            Amazon. Clique em qualquer card para abrir o anúncio original.
          </p>

          <form
            className={`hero__search ${carregando ? 'is-loading' : ''}`}
            onSubmit={enviarBusca}
            aria-busy={carregando}
          >
            <div
              className="search-tabs"
              role="tablist"
              aria-label="Tipo de busca nos scrapers"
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
                aria-label={`Consultar ofertas por ${tipoAtual.rotulo}`}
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
                Coleta ao vivo na Amazon e no Mercado Livre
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
              {tipoBusca === 'isbn'
                ? 'Consultando a Amazon ao vivo via scraper. Essa operação pode levar alguns segundos...'
                : 'Consultando Amazon e Mercado Livre ao vivo via scrapers. Essa operação pode levar alguns segundos...'}
            </div>
            <div className="scraper-columns" aria-hidden="true">
              <section className="scraper-column scraper-column--amazon">
                <header className="scraper-column__header">
                  <div className="scraper-column__identity">
                    <span className="scraper-column__badge">AZ</span>
                    <div>
                      <h3>Amazon</h3>
                      <p>Consultando ofertas...</p>
                    </div>
                  </div>
                </header>
                <div className="scraper-column__list">
                  {Array.from({ length: 2 }).map((_, indice) => (
                    <div className="skeleton-card" key={indice}>
                      <div className="skeleton skeleton-cover" />
                      <div className="skeleton-card__body">
                        <div className="skeleton skeleton--title" />
                        <div className="skeleton skeleton--text short" />
                        <div className="skeleton skeleton--text" />
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="scraper-column scraper-column--mercadolivre">
                <header className="scraper-column__header">
                  <div className="scraper-column__identity">
                    <span className="scraper-column__badge">ML</span>
                    <div>
                      <h3>Mercado Livre</h3>
                      <p>
                        {tipoBusca === 'isbn'
                          ? 'Disponível apenas por título'
                          : 'Consultando ofertas...'}
                      </p>
                    </div>
                  </div>
                </header>
                {tipoBusca === 'isbn' ? (
                  <div className="scraper-column__empty">
                    <span className="scraper-column__empty-icon">
                      <ShoppingBag />
                    </span>
                    <h4>Busca por ISBN somente na Amazon</h4>
                    <p>
                      Pesquise pela aba Título para consultar também o Mercado
                      Livre.
                    </p>
                  </div>
                ) : (
                  <div className="scraper-column__list">
                    {Array.from({ length: 2 }).map((_, indice) => (
                      <div className="skeleton-card" key={indice}>
                        <div className="skeleton skeleton-cover" />
                        <div className="skeleton-card__body">
                          <div className="skeleton skeleton--title" />
                          <div className="skeleton skeleton--text short" />
                          <div className="skeleton skeleton--text" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          </>
        )}

        {!carregando && ofertas !== null && ofertas.length === 0 && (
          <div className="empty-hint" role="status">
            <span className="empty-hint__icon" aria-hidden="true">
              <ShoppingBag />
            </span>
            <div>
              <h2>
                {ultimoTipo === 'isbn'
                  ? 'Nenhum anúncio encontrado na Amazon'
                  : 'Nenhum anúncio encontrado'}
              </h2>
              <p>
                {ultimoTipo === 'isbn'
                  ? `Não encontramos ofertas válidas em BRL na Amazon para “${ultimoTermo}”. Confira os 13 dígitos do ISBN ou pesquise por título.`
                  : `Não encontramos ofertas válidas em BRL na Amazon nem no Mercado Livre para “${ultimoTermo}”. Tente outro título.`}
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
                    ? '1 anúncio encontrado'
                    : `${ofertas.length} anúncios encontrados`}
                </h2>
                <p>
                  Consulta por {ultimoTipo === 'isbn' ? 'ISBN' : 'título'} para
                  “{ultimoTermo}”. Clique em um card para ir direto ao anúncio.
                </p>
              </div>
              {menorPrecoGeral !== null && (
                <span className="badge badge--gold">
                  <Tag aria-hidden="true" />
                  A partir de {formatarPreco(menorPrecoGeral)}
                </span>
              )}
            </div>

            <div className="scraper-columns">
              <ColunaLoja
                lojaConfig={CONFIG_LOJAS.amazon}
                ofertas={ofertasAmazon}
                ultimoTermo={ultimoTermo}
                ultimoTipo={ultimoTipo}
                menorPrecoGeral={menorPrecoGeral}
                comparandoDuasLojas={comparandoDuasLojas}
              />

              <ColunaLoja
                lojaConfig={CONFIG_LOJAS.mercadolivre}
                ofertas={ofertasMercadoLivre}
                ultimoTermo={ultimoTermo}
                ultimoTipo={ultimoTipo}
                menorPrecoGeral={menorPrecoGeral}
                comparandoDuasLojas={comparandoDuasLojas}
              />
            </div>
          </section>
        )}

        {!carregando && !erro && ofertas === null && (
          <div className="empty-hint">
            <span className="empty-hint__icon" aria-hidden="true">
              <ShoppingBag />
            </span>
            <div>
              <h2>Compare anúncios na Amazon e no Mercado Livre</h2>
              <p>
                Escolha <strong>Título</strong> para listar ofertas da Amazon na
                esquerda e do Mercado Livre na direita, ou <strong>ISBN</strong>{' '}
                para consultar a página exata de uma edição na Amazon. Ao clicar
                em qualquer resultado, você será levado direto ao anúncio.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export default ScraperAmazon;
