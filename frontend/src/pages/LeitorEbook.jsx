import { useCallback, useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  BookOpenText,
  Maximize2,
  Minimize2,
  Minus,
  Moon,
  Plus,
  RotateCcw,
  Sun,
  Upload,
} from 'lucide-react';
import { ReactReader, ReactReaderStyle } from 'react-reader';

import { useToast } from '../ui/useToast';

const LIVRO_DEMO = {
  id: 'duna-demo',
  titulo: 'Duna (Amostra)',
  url: '/duna.epub',
};

const CHAVE_FONTE = 'folheia.leitor.fonte';
const CHAVE_TEMA = 'folheia.leitor.tema';

const TEMAS = {
  claro: {
    rotulo: 'Claro',
    fundo: '#ffffff',
    texto: '#172033',
    moldura: '#f7f8fa',
    tocFundo: '#ffffff',
    tocTexto: '#172033',
    tituloCor: '#526079',
  },
  sepia: {
    rotulo: 'Sépia',
    fundo: '#f6eedb',
    texto: '#3c2f1f',
    moldura: '#efe3c6',
    tocFundo: '#f3e8ce',
    tocTexto: '#3c2f1f',
    tituloCor: '#6c5840',
  },
  escuro: {
    rotulo: 'Escuro',
    fundo: '#161e2e',
    texto: '#e5eaf3',
    moldura: '#0f1726',
    tocFundo: '#0f1726',
    tocTexto: '#e5eaf3',
    tituloCor: '#9fb0cc',
  },
};

function chavePosicao(livroId) {
  return `folheia.leitor.pos.${livroId}`;
}

function lerPosicaoSalva(livroId) {
  try {
    return localStorage.getItem(chavePosicao(livroId)) || 0;
  } catch {
    return 0;
  }
}

function lerFonteSalva() {
  try {
    const valor = Number(localStorage.getItem(CHAVE_FONTE));
    return Number.isFinite(valor) && valor >= 75 && valor <= 180 ? valor : 100;
  } catch {
    return 100;
  }
}

function lerTemaSalvo() {
  try {
    const valor = localStorage.getItem(CHAVE_TEMA);
    return valor && TEMAS[valor] ? valor : 'claro';
  } catch {
    return 'claro';
  }
}

function criarSlugArquivo(nome) {
  return (nome || 'ebook')
    .toLowerCase()
    .replace(/\.epub$/i, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '') || 'ebook';
}

function LeitorEbook() {
  const { notificar } = useToast();

  const [livroAtual, setLivroAtual] = useState(LIVRO_DEMO);
  const [localizacao, setLocalizacao] = useState(() =>
    lerPosicaoSalva(LIVRO_DEMO.id),
  );
  const [tamanhoFonte, setTamanhoFonte] = useState(lerFonteSalva);
  const [tema, setTema] = useState(lerTemaSalvo);
  const [modoFoco, setModoFoco] = useState(false);
  const [arrastando, setArrastando] = useState(false);
  const [capituloAtual, setCapituloAtual] = useState('');

  const renditionRef = useRef(null);
  const tocRef = useRef([]);
  const inputArquivoRef = useRef(null);

  const temaConfig = TEMAS[tema] || TEMAS.claro;

  const aplicarEstiloRendition = useCallback(
    (rendition, fonte, nomeTema) => {
      if (!rendition) return;
      const cfg = TEMAS[nomeTema] || TEMAS.claro;
      rendition.themes.fontSize(`${fonte}%`);
      rendition.themes.override('color', cfg.texto);
      rendition.themes.override('background', cfg.fundo);
    },
    [],
  );

  useEffect(() => {
    aplicarEstiloRendition(renditionRef.current, tamanhoFonte, tema);
    try {
      localStorage.setItem(CHAVE_FONTE, String(tamanhoFonte));
      localStorage.setItem(CHAVE_TEMA, tema);
    } catch {
      /* armazenamento indisponível */
    }
  }, [tamanhoFonte, tema, aplicarEstiloRendition]);

  useEffect(() => {
    if (!modoFoco) return undefined;
    const sairComEsc = (evento) => {
      if (evento.key === 'Escape') {
        setModoFoco(false);
      }
    };
    window.addEventListener('keydown', sairComEsc);
    return () => window.removeEventListener('keydown', sairComEsc);
  }, [modoFoco]);

  const abrirArquivoEpub = (arquivo) => {
    if (!arquivo) return;
    if (!arquivo.name.toLowerCase().endsWith('.epub')) {
      notificar('Selecione um arquivo no formato .EPUB.', 'error');
      return;
    }

    const reader = new FileReader();
    reader.onload = (evento) => {
      const id = criarSlugArquivo(arquivo.name);
      const tituloLimpo = arquivo.name.replace(/\.epub$/i, '');
      setLivroAtual({
        id,
        titulo: tituloLimpo,
        url: evento.target.result,
      });
      setLocalizacao(lerPosicaoSalva(id));
      setCapituloAtual('');
      notificar(`“${tituloLimpo}” carregado no leitor.`, 'success');
    };
    reader.onerror = () => {
      notificar('Não foi possível ler o arquivo .EPUB selecionado.', 'error');
    };
    reader.readAsArrayBuffer(arquivo);
  };

  const aoSelecionarArquivo = (evento) => {
    const arquivo = evento.target.files?.[0];
    abrirArquivoEpub(arquivo);
    evento.target.value = '';
  };

  const aoMudarLocalizacao = (epubcfi) => {
    setLocalizacao(epubcfi);
    try {
      localStorage.setItem(chavePosicao(livroAtual.id), String(epubcfi));
    } catch {
      /* armazenamento indisponível */
    }

    if (renditionRef.current && tocRef.current.length > 0) {
      const { displayed } = renditionRef.current.location?.start || {};
      const hrefAtual = renditionRef.current.location?.start?.href;
      const itemToc = tocRef.current.find(
        (cap) => hrefAtual && cap.href && hrefAtual.includes(cap.href.split('#')[0]),
      );
      if (itemToc?.label) {
        const paginaInfo =
          displayed?.page && displayed?.total
            ? ` • Pág. ${displayed.page} de ${displayed.total}`
            : '';
        setCapituloAtual(`${itemToc.label.trim()}${paginaInfo}`);
      } else if (displayed?.page && displayed?.total) {
        setCapituloAtual(`Pág. ${displayed.page} de ${displayed.total}`);
      }
    }
  };

  const voltarAoInicio = () => {
    setLocalizacao(0);
    try {
      localStorage.removeItem(chavePosicao(livroAtual.id));
    } catch {
      /* armazenamento indisponível */
    }
  };

  const carregarDemo = () => {
    setLivroAtual(LIVRO_DEMO);
    setLocalizacao(lerPosicaoSalva(LIVRO_DEMO.id));
    setCapituloAtual('');
  };

  const aoSoltarArquivo = (evento) => {
    evento.preventDefault();
    setArrastando(false);
    const arquivo = evento.dataTransfer?.files?.[0];
    abrirArquivoEpub(arquivo);
  };

  const readerStyles = {
    ...ReactReaderStyle,
    container: {
      ...ReactReaderStyle.container,
      overflow: 'hidden',
    },
    readerArea: {
      ...ReactReaderStyle.readerArea,
      backgroundColor: temaConfig.fundo,
      transition: 'background-color 180ms ease',
    },
    titleArea: {
      ...ReactReaderStyle.titleArea,
      color: temaConfig.tituloCor,
      fontSize: '13px',
      fontWeight: 600,
    },
    tocArea: {
      ...ReactReaderStyle.tocArea,
      background: temaConfig.tocFundo,
      color: temaConfig.tocTexto,
    },
    tocAreaButton: {
      ...ReactReaderStyle.tocAreaButton,
      color: temaConfig.tocTexto,
      borderBottom:
        tema === 'escuro'
          ? '1px solid rgba(255,255,255,0.08)'
          : '1px solid rgba(20,33,61,0.08)',
    },
    arrow: {
      ...ReactReaderStyle.arrow,
      color: temaConfig.tituloCor,
    },
  };

  return (
    <section
      className={`ebook-page ${modoFoco ? 'ebook-page--focus' : ''} ${arrastando ? 'is-dragging' : ''}`}
      onDragOver={(evento) => {
        evento.preventDefault();
        setArrastando(true);
      }}
      onDragLeave={(evento) => {
        if (evento.currentTarget === evento.target) {
          setArrastando(false);
        }
      }}
      onDrop={aoSoltarArquivo}
    >
      <div className="ebook-toolbar">
        <div className="ebook-toolbar__book">
          <span className="ebook-toolbar__icon" aria-hidden="true">
            <BookOpenText size={18} />
          </span>
          <div className="ebook-toolbar__info">
            <h1>{livroAtual.titulo}</h1>
            <p>
              {capituloAtual ||
                'Leitor .EPUB no navegador • Arraste um arquivo .epub para abrir'}
            </p>
          </div>
        </div>

        <div className="ebook-toolbar__controls">
          <input
            ref={inputArquivoRef}
            type="file"
            accept=".epub"
            onChange={aoSelecionarArquivo}
            className="sr-only"
          />

          <button
            type="button"
            className="ebook-btn ebook-btn--primary"
            onClick={() => inputArquivoRef.current?.click()}
          >
            <Upload size={14} aria-hidden="true" />
            Abrir .EPUB
          </button>

          {livroAtual.id !== LIVRO_DEMO.id && (
            <button
              type="button"
              className="ebook-btn"
              onClick={carregarDemo}
              title="Voltar para a amostra de Duna"
            >
              <BookOpen size={14} aria-hidden="true" />
              Amostra Duna
            </button>
          )}

          <div className="ebook-control-group" role="group" aria-label="Tamanho da fonte">
            <button
              type="button"
              className="ebook-icon-btn"
              onClick={() => setTamanhoFonte((v) => Math.max(75, v - 10))}
              title="Diminuir fonte"
              aria-label="Diminuir fonte"
            >
              <Minus size={14} />
            </button>
            <span className="ebook-font-value">{tamanhoFonte}%</span>
            <button
              type="button"
              className="ebook-icon-btn"
              onClick={() => setTamanhoFonte((v) => Math.min(180, v + 10))}
              title="Aumentar fonte"
              aria-label="Aumentar fonte"
            >
              <Plus size={14} />
            </button>
          </div>

          <div className="ebook-control-group" role="group" aria-label="Tema de leitura">
            <button
              type="button"
              className={`ebook-theme-btn ${tema === 'claro' ? 'is-active' : ''}`}
              onClick={() => setTema('claro')}
              title="Tema claro"
            >
              <Sun size={13} aria-hidden="true" />
              Claro
            </button>
            <button
              type="button"
              className={`ebook-theme-btn ${tema === 'sepia' ? 'is-active' : ''}`}
              onClick={() => setTema('sepia')}
              title="Tema sépia"
            >
              Sépia
            </button>
            <button
              type="button"
              className={`ebook-theme-btn ${tema === 'escuro' ? 'is-active' : ''}`}
              onClick={() => setTema('escuro')}
              title="Tema escuro"
            >
              <Moon size={13} aria-hidden="true" />
              Escuro
            </button>
          </div>

          <button
            type="button"
            className="ebook-icon-btn"
            onClick={voltarAoInicio}
            title="Voltar para o início do livro"
            aria-label="Voltar para o início do livro"
          >
            <RotateCcw size={14} />
          </button>

          <button
            type="button"
            className="ebook-icon-btn"
            onClick={() => setModoFoco((ativo) => !ativo)}
            title={modoFoco ? 'Sair do modo foco (Esc)' : 'Modo foco (tela cheia)'}
            aria-label={modoFoco ? 'Sair do modo foco' : 'Ativar modo foco'}
          >
            {modoFoco ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
          </button>
        </div>
      </div>

      <div
        className="ebook-stage"
        style={{ backgroundColor: temaConfig.moldura }}
      >
        {arrastando && (
          <div className="ebook-drop-overlay" aria-live="polite">
            <Upload size={28} aria-hidden="true" />
            <strong>Solte seu arquivo .EPUB aqui para ler</strong>
          </div>
        )}

        <ReactReader
          key={livroAtual.id}
          url={livroAtual.url}
          title={livroAtual.titulo}
          location={localizacao}
          locationChanged={aoMudarLocalizacao}
          tocChanged={(toc) => {
            tocRef.current = toc || [];
          }}
          readerStyles={readerStyles}
          getRendition={(rendition) => {
            renditionRef.current = rendition;
            aplicarEstiloRendition(rendition, tamanhoFonte, tema);
          }}
        />
      </div>
    </section>
  );
}

export default LeitorEbook;
