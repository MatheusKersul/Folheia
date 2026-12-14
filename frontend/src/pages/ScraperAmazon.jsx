import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Clock,
  ExternalLink,
  Search,
  ShoppingBag,
  Tag,
  Zap,
} from 'lucide-react';

import { api } from '../api';
import { useAuth } from '../auth/useAuth';
import BookCover from '../components/BookCover';
import { useToast } from '../ui/useToast';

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

const SUGESTOES_SCRAPER = [
  'Dom Casmurro',
  'Duna',
  '1984',
  'O Pequeno Príncipe',
];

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
    return Array.isArray(dados) ? dados.slice(0, 6) : [];
  } catch {
    return [];
  }
}

function salvarRecentesLista(atuais, novoItem) {
  const filtrada = atuais.filter(
    (atual) =>
      !(
        atual.tipo === novoItem.tipo &&
        atual.termo.toLowerCase() === novoItem.termo.toLowerCase()
      ),
  );
  const proxima = [novoItem, ...filtrada].slice(0, 6);
  try {
    localStorage.setItem(CHAVE_RECENTES, JSON.stringify(proxima));
  } catch {
    /* armazenamento indisponível */
  }
  return proxima;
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
    ? 'Disponível apenas por título'
    : ofertas.length === 0
      ? 'Nenhum anúncio'
      : ofertas.length === 1
        ? '1 anúncio'
        : `${ofertas.length} anúncios`;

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
                Selecione <strong>Título</strong> na barra superior para comparar
                Amazon e Mercado Livre lado a lado.
              </p>
            </>
          ) : (
            <>
              <h4>
                Nenhum anúncio {lojaConfig.preposicao} {lojaConfig.nome}
              </h4>
              <p>
                Não encontramos ofertas compatíveis em BRL para “{ultimoTermo}”.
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
                    <div className="scraper-card__title-wrap">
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
                          {comparandoDuasLojas ? 'Menor na loja' : 'Menor preço'}
                        </span>
                      )}
                      <span className="scraper-card__price">
                        {formatarPreco(oferta.preco)}
                      </span>
                    </div>
                  </div>

                  <div className="library-card__footer">
                    <span className="scraper-card__store-pill">
                      {oferta.loja || lojaConfig.nome}
                    </span>
                    {temLink ? (
                      <span className="scraper-card__link">
                        Abrir anúncio
                        <ExternalLink size={13} aria-hidden="true" />
                      </span>
                    ) : (
                      <span className="scraper-card__link scraper-card__link--muted">
                        Link indisponível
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
  const [searchParams, setSearchParams] = useSearchParams();

  const tipoParam = (searchParams.get('tipo') || 'titulo').toLowerCase();
  const tipoAtivo = tipoParam === 'isbn' ? 'isbn' : 'titulo';
  const termoAtivo = (searchParams.get('termo') || '').trim();
  const isbnInvalido =
    Boolean(termoAtivo) &&
    tipoAtivo === 'isbn' &&
    !/^\d{13}$/.test(termoAtivo.replace(/[\s-]/g, ''));
  const chaveBusca = termoAtivo && !isbnInvalido ? `${tipoAtivo}:${termoAtivo}` : '';

  const [estado, setEstado] = useState({
    chave: '',
    ofertas: null,
    erro: '',
  });
  const [recentes, setRecentes] = useState(lerRecentes);

  useEffect(() => {
    if (!chaveBusca) {
      return undefined;
    }

    let cancelado = false;

    api
      .buscarPrecos(token, { tipo: tipoAtivo, termo: termoAtivo })
      .then((resposta) => {
        if (cancelado) return;
        const lista = [...(resposta?.ofertas || [])].sort(
          (a, b) => Number(a.preco || 0) - Number(b.preco || 0),
        );
        setEstado({ chave: chaveBusca, ofertas: lista, erro: '' });
        setRecentes((atuais) =>
          salvarRecentesLista(atuais, { tipo: tipoAtivo, termo: termoAtivo }),
        );
      })
      .catch((falha) => {
        if (cancelado) return;
        if (falha.status === 401) {
          logout();
          notificar(
            'Sua sessão expirou. Entre novamente para comparar preços.',
            'info',
          );
          navigate('/login', { state: { from: '/scraper' } });
          return;
        }
        setEstado({
          chave: chaveBusca,
          ofertas: null,
          erro: falha.message || 'Erro ao consultar as lojas.',
        });
      });

    return () => {
      cancelado = true;
    };
  }, [chaveBusca, tipoAtivo, termoAtivo, token, logout, notificar, navigate]);

  const carregando = Boolean(chaveBusca && estado.chave !== chaveBusca);
  const ofertas =
    chaveBusca && estado.chave === chaveBusca ? estado.ofertas : null;
  const erro = isbnInvalido
    ? 'Para busca por ISBN, informe um ISBN-13 válido com 13 dígitos.'
    : chaveBusca && estado.chave === chaveBusca
      ? estado.erro
      : '';

  const pesquisar = (tipo, termo) => {
    const limpo = (termo || '').trim();
    if (!limpo) return;
    setSearchParams({ tipo, termo: limpo });
  };

  const limparRecentes = () => {
    try {
      localStorage.removeItem(CHAVE_RECENTES);
    } catch {
      /* armazenamento indisponível */
    }
    setRecentes([]);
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
    <div className="home home--compact">
      <div className="context-strip">
        <div className="context-strip__summary">
          <Zap size={14} aria-hidden="true" />
          <span>
            <strong>Comparador em tempo real</strong> — Amazon &amp; Mercado Livre
            {termoAtivo ? (
              <>
                {' '}
                • Buscando <strong>“{termoAtivo}”</strong> ({tipoAtivo})
              </>
            ) : (
              ' • Use a barra de busca no topo'
            )}
          </span>
        </div>

        {recentes.length > 0 && (
          <div className="context-strip__chips">
            <Clock size={12} aria-hidden="true" />
            {recentes.map((item) => (
              <button
                key={`${item.tipo}-${item.termo}`}
                type="button"
                className="strip-chip"
                onClick={() => pesquisar(item.tipo, item.termo)}
              >
                {item.termo}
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

      <div className="results">
        {erro && (
          <div className="alert alert--error" role="alert">
            {erro}
          </div>
        )}

        {carregando && (
          <>
            <div className="alert alert--info" role="status">
              {tipoAtivo === 'isbn'
                ? `Consultando a Amazon ao vivo para o ISBN ${termoAtivo}...`
                : `Consultando Amazon e Mercado Livre ao vivo para “${termoAtivo}”...`}
            </div>
            <div className="scraper-columns" aria-hidden="true">
              {['amazon', 'mercadolivre'].map((id) => (
                <section
                  key={id}
                  className={`scraper-column scraper-column--${id}`}
                >
                  <header className="scraper-column__header">
                    <div className="scraper-column__identity">
                      <span className="scraper-column__badge">
                        {id === 'amazon' ? 'AZ' : 'ML'}
                      </span>
                      <div>
                        <h3>{id === 'amazon' ? 'Amazon' : 'Mercado Livre'}</h3>
                        <p>
                          {id === 'mercadolivre' && tipoAtivo === 'isbn'
                            ? 'Somente por título'
                            : 'Consultando ofertas...'}
                        </p>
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
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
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
              <h3>Nenhum anúncio compatível encontrado</h3>
              <p>
                {tipoAtivo === 'isbn'
                  ? `Não encontramos ofertas válidas em BRL na Amazon para “${termoAtivo}”.`
                  : `Não encontramos ofertas compatíveis com “${termoAtivo}” na Amazon nem no Mercado Livre.`}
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
                  Ordenados pelo menor preço • Consulta por{' '}
                  {tipoAtivo === 'isbn' ? 'ISBN' : 'título'} para “{termoAtivo}”.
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
                ultimoTermo={termoAtivo}
                ultimoTipo={tipoAtivo}
                menorPrecoGeral={menorPrecoGeral}
                comparandoDuasLojas={comparandoDuasLojas}
              />

              <ColunaLoja
                lojaConfig={CONFIG_LOJAS.mercadolivre}
                ofertas={ofertasMercadoLivre}
                ultimoTermo={termoAtivo}
                ultimoTipo={tipoAtivo}
                menorPrecoGeral={menorPrecoGeral}
                comparandoDuasLojas={comparandoDuasLojas}
              />
            </div>
          </section>
        )}

        {!carregando && !erro && ofertas === null && (
          <section className="compact-banner">
            <div className="compact-banner__text">
              <span className="compact-banner__eyebrow">
                <ShoppingBag size={12} aria-hidden="true" />
                Amazon &amp; Mercado Livre ao vivo
              </span>
              <h1>Compare ofertas de livros lado a lado.</h1>
              <p>
                Digite o título ou ISBN-13 na barra superior para comparar anúncios
                reais em BRL (com filtro automático contra patrocinados irrelevantes).
              </p>
            </div>

            <div className="compact-banner__chips">
              {SUGESTOES_SCRAPER.map((titulo) => (
                <button
                  key={titulo}
                  type="button"
                  className="banner-chip"
                  onClick={() => pesquisar('titulo', titulo)}
                >
                  <Search size={12} aria-hidden="true" />
                  {titulo}
                </button>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

export default ScraperAmazon;
