import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Barcode, BookOpen, CornerDownLeft, User } from 'lucide-react';

import { api } from '../api';

const DEBOUNCE_MS = 250;
const LISTA_VAZIA = [];

function minimoCaracteres(tipo) {
  return tipo === 'isbn' ? 3 : 2;
}

function normalizarTermoMinimo(tipo, termo) {
  const limpo = (termo || '').trim();
  return tipo === 'isbn' ? limpo.replace(/[\s-]/g, '') : limpo;
}

function SearchSuggestions({
  anchorRef,
  inputRef,
  tipo = 'titulo',
  termo = '',
  aberto = false,
  desabilitado = false,
  limite = 8,
  id = 'sugestoes-busca',
  onSelecionar,
  onFechar,
}) {
  const dropdownRef = useRef(null);
  const [resultado, setResultado] = useState({ chave: '', itens: [] });
  const [chaveCarregando, setChaveCarregando] = useState('');
  const [selecao, setSelecao] = useState({ chave: '', indice: -1 });
  const [posicao, setPosicao] = useState(null);

  const termoLimpo = (termo || '').trim();
  const termoEfetivo = normalizarTermoMinimo(tipo, termoLimpo);
  const prontoParaBuscar =
    aberto && !desabilitado && termoEfetivo.length >= minimoCaracteres(tipo);
  const chaveAtual = prontoParaBuscar ? `${tipo}:${termoLimpo}:${limite}` : '';

  // Busca com debounce e cancelamento via AbortController
  useEffect(() => {
    if (!chaveAtual) {
      return undefined;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setChaveCarregando(chaveAtual);
      try {
        const resposta = await api.sugerirLivros(
          { tipo, termo: termoLimpo, limite },
          { signal: controller.signal },
        );
        if (!controller.signal.aborted) {
          const itens = Array.isArray(resposta?.sugestoes)
            ? resposta.sugestoes
            : [];
          setResultado({ chave: chaveAtual, itens });
          setSelecao({ chave: chaveAtual, indice: -1 });
        }
      } catch (erro) {
        if (erro?.name !== 'AbortError' && !controller.signal.aborted) {
          setResultado({ chave: chaveAtual, itens: [] });
        }
      } finally {
        if (!controller.signal.aborted) {
          setChaveCarregando((atual) => (atual === chaveAtual ? '' : atual));
        }
      }
    }, DEBOUNCE_MS);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [chaveAtual, tipo, termoLimpo, limite]);

  const sugestoes =
    chaveAtual && resultado.chave === chaveAtual ? resultado.itens : LISTA_VAZIA;
  const carregando = Boolean(chaveAtual && chaveCarregando === chaveAtual);
  const indiceAtivo = selecao.chave === chaveAtual ? selecao.indice : -1;
  const visivel = prontoParaBuscar && (sugestoes.length > 0 || carregando);

  // Calcula posição do Portal ancorado à barra de busca
  useLayoutEffect(() => {
    if (!visivel || !anchorRef?.current) {
      return undefined;
    }

    const atualizarPosicao = () => {
      const elemento = anchorRef.current;
      if (!elemento) return;
      const rect = elemento.getBoundingClientRect();
      setPosicao({
        top: rect.bottom + 8,
        left: rect.left,
        width: rect.width,
      });
    };

    const rafId = window.requestAnimationFrame(atualizarPosicao);
    window.addEventListener('resize', atualizarPosicao);
    window.addEventListener('scroll', atualizarPosicao, true);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener('resize', atualizarPosicao);
      window.removeEventListener('scroll', atualizarPosicao, true);
    };
  }, [visivel, anchorRef]);

  // Fecha ao clicar fora
  useEffect(() => {
    if (!aberto) return undefined;

    const aoClicarFora = (evento) => {
      const alvo = evento.target;
      if (
        anchorRef?.current?.contains(alvo) ||
        dropdownRef.current?.contains(alvo)
      ) {
        return;
      }
      onFechar?.();
    };

    document.addEventListener('mousedown', aoClicarFora);
    return () => document.removeEventListener('mousedown', aoClicarFora);
  }, [aberto, anchorRef, onFechar]);

  // Navegação por teclado direto no input de busca
  useEffect(() => {
    const input = inputRef?.current;
    if (!input || !visivel) return undefined;

    const aoTeclar = (evento) => {
      if (evento.key === 'Escape') {
        evento.preventDefault();
        onFechar?.();
        return;
      }

      if (sugestoes.length === 0) return;

      if (evento.key === 'ArrowDown') {
        evento.preventDefault();
        setSelecao((atual) => {
          const base = atual.chave === chaveAtual ? atual.indice : -1;
          return { chave: chaveAtual, indice: (base + 1) % sugestoes.length };
        });
      } else if (evento.key === 'ArrowUp') {
        evento.preventDefault();
        setSelecao((atual) => {
          const base = atual.chave === chaveAtual ? atual.indice : -1;
          return {
            chave: chaveAtual,
            indice: base <= 0 ? sugestoes.length - 1 : base - 1,
          };
        });
      } else if (evento.key === 'Enter' && indiceAtivo >= 0) {
        evento.preventDefault();
        const escolhido = sugestoes[indiceAtivo];
        if (escolhido) {
          onSelecionar?.(escolhido);
        }
      }
    };

    input.addEventListener('keydown', aoTeclar);
    return () => input.removeEventListener('keydown', aoTeclar);
  }, [inputRef, visivel, chaveAtual, sugestoes, indiceAtivo, onSelecionar, onFechar]);

  if (!visivel || !posicao) {
    return null;
  }

  const IconePadrao =
    tipo === 'autor' ? User : tipo === 'isbn' ? Barcode : BookOpen;

  return createPortal(
    <div
      ref={dropdownRef}
      id={id}
      role="listbox"
      aria-label="Sugestões do catálogo"
      className="search-suggestions"
      style={{
        top: `${posicao.top}px`,
        left: `${posicao.left}px`,
        width: `${posicao.width}px`,
      }}
    >
      <div className="search-suggestions__header">
        <span>Sugestões do catálogo</span>
        {carregando && (
          <span className="search-suggestions__status">Buscando...</span>
        )}
      </div>

      {sugestoes.length > 0 && (
        <ul className="search-suggestions__list">
          {sugestoes.map((item, indice) => {
            const ativo = indice === indiceAtivo;
            const linhaPrincipal =
              tipo === 'autor' ? item.autor || item.titulo : item.titulo;
            const detalhes =
              tipo === 'autor'
                ? item.titulo
                  ? `Obra no catálogo: ${item.titulo}`
                  : ''
                : [item.autor, item.isbn].filter(Boolean).join(' • ');

            return (
              <li
                key={`${item.isbn || ''}-${item.titulo}-${item.autor || ''}-${indice}`}
                role="option"
                aria-selected={ativo}
                className={`search-suggestions__item ${ativo ? 'is-active' : ''}`}
                onMouseEnter={() =>
                  setSelecao({ chave: chaveAtual, indice })
                }
                onMouseDown={(evento) => {
                  evento.preventDefault();
                  onSelecionar?.(item);
                }}
              >
                <span className="search-suggestions__thumb" aria-hidden="true">
                  {item.images_url && tipo !== 'autor' ? (
                    <img src={item.images_url} alt="" loading="lazy" />
                  ) : (
                    <IconePadrao size={16} />
                  )}
                </span>

                <span className="search-suggestions__text">
                  <strong className="search-suggestions__title">
                    {linhaPrincipal}
                  </strong>
                  {detalhes && (
                    <span className="search-suggestions__meta">{detalhes}</span>
                  )}
                </span>

                <span className="search-suggestions__hint" aria-hidden="true">
                  <CornerDownLeft size={14} />
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </div>,
    document.body,
  );
}

export default SearchSuggestions;
