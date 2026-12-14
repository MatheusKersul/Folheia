import { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  BookOpenText,
  ChevronDown,
  LayoutDashboard,
  Library,
  LogIn,
  LogOut,
  Menu,
  Search,
  ShoppingBag,
  Sparkles,
  UserPlus,
  UserRound,
  X,
} from 'lucide-react';
import {
  Link,
  NavLink,
  useLocation,
  useNavigate,
  useSearchParams,
} from 'react-router-dom';

import { useAuth } from '../auth/useAuth';
import { useToast } from '../ui/useToast';
import Brand from './Brand';
import SearchSuggestions from './SearchSuggestions';

const OPCOES_CATALOGO = [
  { valor: 'titulo', rotulo: 'Título' },
  { valor: 'autor', rotulo: 'Autor' },
  { valor: 'isbn', rotulo: 'ISBN' },
];

const OPCOES_SCRAPER = [
  { valor: 'titulo', rotulo: 'Título' },
  { valor: 'isbn', rotulo: 'ISBN' },
];

const ATALHOS_CATALOGO = [
  'Dom Casmurro',
  'Duna',
  '1984',
  'O Pequeno Príncipe',
];

function classeSubnavLink({ isActive }) {
  return isActive ? 'subnav-link active' : 'subnav-link';
}

function classeMobileLink({ isActive }) {
  return isActive ? 'nav-link active' : 'nav-link';
}

function iniciaisDe(nome) {
  const partes = (nome || 'Leitor').trim().split(/\s+/);
  if (partes.length === 1) {
    return partes[0].slice(0, 2).toUpperCase();
  }
  return `${partes[0][0]}${partes[partes.length - 1][0]}`.toUpperCase();
}

function primeiroNomeDe(nome) {
  const limpo = (nome || 'Leitor').trim();
  return limpo.split(/\s+/)[0] || 'Leitor';
}

function Header() {
  const { usuario, logout } = useAuth();
  const { notificar } = useToast();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [searchParams] = useSearchParams();

  const ehScraper = pathname === '/scraper';
  const opcoesTipo = ehScraper ? OPCOES_SCRAPER : OPCOES_CATALOGO;
  const chaveUrl = `${pathname}?${searchParams.toString()}`;
  const tipoUrlBruto = (searchParams.get('tipo') || 'titulo').toLowerCase();
  const tipoUrl = opcoesTipo.some((o) => o.valor === tipoUrlBruto)
    ? tipoUrlBruto
    : 'titulo';
  const termoUrl = searchParams.get('termo') || '';

  const [edicao, setEdicao] = useState({
    origem: '',
    tipo: 'titulo',
    termo: '',
  });
  const [sugestoesAbertas, setSugestoesAbertas] = useState(false);
  const [menuMobile, setMenuMobile] = useState(false);
  const [menuUsuario, setMenuUsuario] = useState(false);

  const menuUsuarioRef = useRef(null);
  const searchBoxRef = useRef(null);
  const entradaRef = useRef(null);

  const tipoAtual = edicao.origem === chaveUrl ? edicao.tipo : tipoUrl;
  const termoAtual = edicao.origem === chaveUrl ? edicao.termo : termoUrl;

  const fecharMenus = () => {
    setMenuMobile(false);
    setMenuUsuario(false);
    setSugestoesAbertas(false);
  };

  useEffect(() => {
    const aoTeclarGlobal = (evento) => {
      if (evento.key === 'Escape') {
        setMenuMobile(false);
        setMenuUsuario(false);
        setSugestoesAbertas(false);
        return;
      }

      const alvo = document.activeElement;
      const digitando =
        alvo &&
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(alvo.tagName);

      if (evento.key === '/' && !digitando) {
        evento.preventDefault();
        entradaRef.current?.focus();
        entradaRef.current?.select();
      }
    };

    document.addEventListener('keydown', aoTeclarGlobal);
    return () => document.removeEventListener('keydown', aoTeclarGlobal);
  }, []);

  useEffect(() => {
    if (!menuUsuario) {
      return undefined;
    }

    const fecharAoCliqueFora = (evento) => {
      if (
        menuUsuarioRef.current &&
        !menuUsuarioRef.current.contains(evento.target)
      ) {
        setMenuUsuario(false);
      }
    };

    document.addEventListener('mousedown', fecharAoCliqueFora);
    return () => document.removeEventListener('mousedown', fecharAoCliqueFora);
  }, [menuUsuario]);

  const navegarParaBusca = (tipo, termoBruto, destinoForcado) => {
    const termoLimpo = (termoBruto || '').trim();
    if (!termoLimpo) {
      entradaRef.current?.focus();
      return;
    }

    const destino = destinoForcado || (ehScraper ? '/scraper' : '/');
    const params = new URLSearchParams({ tipo, termo: termoLimpo });
    fecharMenus();
    navigate(`${destino}?${params.toString()}`);
  };

  const enviarBusca = (evento) => {
    evento.preventDefault();
    navegarParaBusca(tipoAtual, termoAtual);
  };

  const selecionarSugestao = (sugestao) => {
    setSugestoesAbertas(false);

    if (ehScraper) {
      if (tipoAtual === 'isbn' && sugestao.isbn) {
        navegarParaBusca('isbn', sugestao.isbn, '/scraper');
        return;
      }
      navegarParaBusca('titulo', sugestao.titulo || '', '/scraper');
      return;
    }

    if (tipoAtual === 'autor') {
      navegarParaBusca('autor', sugestao.autor || '', '/');
      return;
    }

    if (sugestao.isbn) {
      const params = new URLSearchParams({
        tipo: 'isbn',
        termo: sugestao.isbn,
      });
      if (sugestao.titulo) {
        params.set('rotulo', sugestao.titulo);
      }
      fecharMenus();
      navigate(`/?${params.toString()}`);
      return;
    }

    navegarParaBusca('titulo', sugestao.titulo || '', '/');
  };

  const sair = () => {
    logout();
    fecharMenus();
    notificar('Sessão encerrada. Até a próxima leitura!', 'info');
    navigate('/');
  };

  const placeholderBusca = ehScraper
    ? tipoAtual === 'isbn'
      ? 'Comparar por ISBN-13 na Amazon (ex.: 9788594540188)...'
      : 'Comparar preços na Amazon e Mercado Livre...'
    : tipoAtual === 'autor'
      ? 'Pesquisar autor no catálogo Folheia...'
      : tipoAtual === 'isbn'
        ? 'Pesquisar por ISBN-13 (ex.: 9788535902778)...'
        : 'Pesquisar livros no Folheia (atalho /)...';

  return (
    <header className="site-header">
      {/* Barra principal escura (estilo Amazon) */}
      <div className="site-header__main">
        <div className="site-header__inner">
          <div className="site-header__left">
            <Brand tagline={false} onClick={fecharMenus} />
            <span className="header-scope" title={ehScraper ? 'Busca ativa no comparador de preços' : 'Busca ativa no catálogo de livros'}>
              <small>{ehScraper ? 'Comparando em' : 'Acervo oficial'}</small>
              <strong>{ehScraper ? 'Amazon & ML' : 'Catálogo BR'}</strong>
            </span>
          </div>

          <form
            className="header-search"
            onSubmit={enviarBusca}
            role="search"
            aria-label={ehScraper ? 'Comparar ofertas nas lojas' : 'Pesquisar no catálogo'}
          >
            <div className="header-search__box" ref={searchBoxRef}>
              <select
                className="header-search__select"
                aria-label="Filtrar tipo de busca"
                value={tipoAtual}
                onChange={(evento) =>
                  setEdicao({
                    origem: chaveUrl,
                    tipo: evento.target.value,
                    termo: termoAtual,
                  })
                }
              >
                {opcoesTipo.map((opcao) => (
                  <option key={opcao.valor} value={opcao.valor}>
                    {opcao.rotulo}
                  </option>
                ))}
              </select>

              <input
                ref={entradaRef}
                type={tipoAtual === 'isbn' ? 'search' : 'text'}
                className="header-search__input"
                placeholder={placeholderBusca}
                aria-label="Termo de pesquisa"
                aria-autocomplete="list"
                aria-controls="sugestoes-header"
                aria-expanded={sugestoesAbertas}
                autoComplete="off"
                inputMode={tipoAtual === 'isbn' ? 'numeric' : 'text'}
                value={termoAtual}
                onFocus={() => setSugestoesAbertas(true)}
                onChange={(evento) => {
                  setEdicao({
                    origem: chaveUrl,
                    tipo: tipoAtual,
                    termo: evento.target.value,
                  });
                  setSugestoesAbertas(true);
                }}
              />

              <button
                type="submit"
                className="header-search__submit"
                aria-label="Pesquisar"
                title="Pesquisar"
              >
                <Search size={18} aria-hidden="true" />
              </button>

              <SearchSuggestions
                id="sugestoes-header"
                anchorRef={searchBoxRef}
                inputRef={entradaRef}
                tipo={tipoAtual}
                termo={termoAtual}
                aberto={sugestoesAbertas}
                onFechar={() => setSugestoesAbertas(false)}
                onSelecionar={selecionarSugestao}
              />
            </div>
          </form>

          <div className="site-actions">
            <div className="user-menu" ref={menuUsuarioRef}>
              <button
                type="button"
                className="header-account"
                onClick={() => setMenuUsuario((aberto) => !aberto)}
                aria-expanded={menuUsuario}
                aria-haspopup="true"
              >
                <span className="header-account__lines">
                  <small>
                    {usuario
                      ? `Olá, ${primeiroNomeDe(usuario.nome)}`
                      : 'Olá, faça login'}
                  </small>
                  <strong>
                    {usuario ? 'Minha Conta' : 'Contas e Listas'}
                    <ChevronDown size={13} aria-hidden="true" />
                  </strong>
                </span>
              </button>

              {menuUsuario && (
                <div className="user-menu__panel" role="menu">
                  {usuario ? (
                    <>
                      <div className="user-menu__identity">
                        <strong>{usuario.nome}</strong>
                        <span>{usuario.email}</span>
                      </div>

                      <NavLink
                        to="/biblioteca"
                        className="user-menu__item"
                        role="menuitem"
                        onClick={fecharMenus}
                      >
                        <Library />
                        Minha biblioteca
                      </NavLink>

                      <NavLink
                        to="/leitor"
                        className="user-menu__item"
                        role="menuitem"
                        onClick={fecharMenus}
                      >
                        <BookOpenText />
                        Leitor de eBook
                      </NavLink>

                      <NavLink
                        to="/scraper"
                        className="user-menu__item"
                        role="menuitem"
                        onClick={fecharMenus}
                      >
                        <ShoppingBag />
                        Comparar ofertas
                      </NavLink>

                      <NavLink
                        to="/perfil"
                        className="user-menu__item"
                        role="menuitem"
                        onClick={fecharMenus}
                      >
                        <UserRound />
                        Meu perfil e privacidade
                      </NavLink>

                      {usuario.permissoes === 'admin' && (
                        <NavLink
                          to="/admin"
                          className="user-menu__item"
                          role="menuitem"
                          onClick={fecharMenus}
                        >
                          <LayoutDashboard />
                          Painel do administrador
                        </NavLink>
                      )}

                      <button
                        type="button"
                        className="user-menu__item user-menu__item--danger"
                        onClick={sair}
                        role="menuitem"
                      >
                        <LogOut />
                        Sair da conta
                      </button>
                    </>
                  ) : (
                    <div className="user-menu__guest">
                      <Link
                        to="/login"
                        className="btn btn--gold user-menu__guest-btn"
                        role="menuitem"
                        onClick={fecharMenus}
                      >
                        <LogIn size={15} aria-hidden="true" />
                        Faça seu login
                      </Link>
                      <p className="user-menu__guest-hint">
                        Novo leitor?{' '}
                        <Link to="/cadastro" onClick={fecharMenus}>
                          Criar conta grátis
                        </Link>
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>

            <NavLink
              to="/biblioteca"
              className="header-shortcut"
              onClick={fecharMenus}
              title="Minha biblioteca"
            >
              <Library size={19} aria-hidden="true" />
              <span className="header-shortcut__lines">
                <small>Sua estante</small>
                <strong>Biblioteca</strong>
              </span>
            </NavLink>

            {usuario?.permissoes === 'admin' && (
              <NavLink
                to="/admin"
                className="icon-button"
                title="Painel do administrador"
                aria-label="Painel do administrador"
                onClick={fecharMenus}
              >
                <LayoutDashboard />
              </NavLink>
            )}

            <button
              type="button"
              className="menu-toggle"
              onClick={() => setMenuMobile((aberto) => !aberto)}
              aria-expanded={menuMobile}
              aria-controls="menu-mobile"
              aria-label={menuMobile ? 'Fechar menu' : 'Abrir menu'}
            >
              {menuMobile ? <X /> : <Menu />}
            </button>
          </div>
        </div>
      </div>

      {/* Barra superior auxiliar */}
      <nav className="site-subnav" aria-label="Navegação auxiliar">
        <div className="site-subnav__inner">
          <div className="site-subnav__links">
            <NavLink to="/" end className={classeSubnavLink} onClick={fecharMenus}>
              <BookOpen size={14} aria-hidden="true" />
              Catálogo
            </NavLink>
            <NavLink to="/scraper" className={classeSubnavLink} onClick={fecharMenus}>
              <ShoppingBag size={14} aria-hidden="true" />
              Comparar Preços
            </NavLink>
            <NavLink to="/leitor" className={classeSubnavLink} onClick={fecharMenus}>
              <BookOpenText size={14} aria-hidden="true" />
              Leitor de eBook
            </NavLink>
            <NavLink to="/biblioteca" className={classeSubnavLink} onClick={fecharMenus}>
              <Library size={14} aria-hidden="true" />
              Minha Biblioteca
            </NavLink>
            {usuario && (
              <NavLink to="/perfil" className={classeSubnavLink} onClick={fecharMenus}>
                <UserRound size={14} aria-hidden="true" />
                Perfil
              </NavLink>
            )}
            {usuario?.permissoes === 'admin' && (
              <NavLink to="/admin" className={classeSubnavLink} onClick={fecharMenus}>
                <LayoutDashboard size={14} aria-hidden="true" />
                Admin
              </NavLink>
            )}
          </div>

          <div className="site-subnav__quick" aria-label="Sugestões rápidas">
            <span className="site-subnav__quick-label">
              <Sparkles size={12} aria-hidden="true" />
              Em alta:
            </span>
            {ATALHOS_CATALOGO.map((titulo) => (
              <button
                key={titulo}
                type="button"
                className="subnav-quick-chip"
                onClick={() => navegarParaBusca('titulo', titulo)}
              >
                {titulo}
              </button>
            ))}
          </div>
        </div>
      </nav>

      {/* Menu Mobile */}
      <div
        id="menu-mobile"
        className={`mobile-nav ${menuMobile ? 'is-open' : ''}`}
      >
        <div className="mobile-nav__inner">
          <NavLink to="/" end className={classeMobileLink} onClick={fecharMenus}>
            <Search />
            Catálogo de obras
          </NavLink>
          <NavLink to="/scraper" className={classeMobileLink} onClick={fecharMenus}>
            <ShoppingBag />
            Comparar preços (Amazon &amp; ML)
          </NavLink>
          <NavLink to="/leitor" className={classeMobileLink} onClick={fecharMenus}>
            <BookOpenText />
            Leitor de eBook (.EPUB)
          </NavLink>
          <NavLink to="/biblioteca" className={classeMobileLink} onClick={fecharMenus}>
            <Library />
            Minha biblioteca
          </NavLink>
          {usuario && (
            <NavLink to="/perfil" className={classeMobileLink} onClick={fecharMenus}>
              <UserRound />
              Meu perfil e privacidade
            </NavLink>
          )}
          {usuario?.permissoes === 'admin' && (
            <NavLink to="/admin" className={classeMobileLink} onClick={fecharMenus}>
              <LayoutDashboard />
              Painel do administrador
            </NavLink>
          )}

          <div className="mobile-nav__divider" />

          {usuario ? (
            <>
              <div className="mobile-user">
                <span className="avatar" aria-hidden="true">
                  {iniciaisDe(usuario.nome)}
                </span>
                <div>
                  <strong>{usuario.nome}</strong>
                  <span>{usuario.email}</span>
                </div>
              </div>
              <button type="button" className="nav-link" onClick={sair}>
                <LogOut />
                Sair da conta
              </button>
            </>
          ) : (
            <div className="mobile-nav__actions">
              <NavLink
                to="/login"
                className="header-cta header-cta--ghost"
                onClick={fecharMenus}
              >
                <LogIn size={15} aria-hidden="true" />
                Entrar
              </NavLink>
              <NavLink
                to="/cadastro"
                className="header-cta header-cta--solid"
                onClick={fecharMenus}
              >
                <UserPlus size={15} aria-hidden="true" />
                Criar conta
              </NavLink>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export default Header;
