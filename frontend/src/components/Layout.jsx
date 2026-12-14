import { useEffect } from 'react';
import { Outlet, useLocation } from 'react-router-dom';

import Footer from './Footer';
import Header from './Header';

const TITULOS = {
  '/': 'Folheia — Catálogo e Comparador de Livros',
  '/biblioteca': 'Minha biblioteca — Folheia',
  '/scraper': 'Comparar preços — Folheia',
  '/leitor': 'Leitor de eBook — Folheia',
  '/perfil': 'Meu perfil — Folheia',
  '/login': 'Entrar — Folheia',
  '/cadastro': 'Criar conta — Folheia',
  '/404': 'Página não encontrada — Folheia',
};

function Layout() {
  const { pathname } = useLocation();

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' });
    document.title = TITULOS[pathname] || 'Folheia';
  }, [pathname]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#conteudo">
        Pular para o conteúdo
      </a>

      <Header />

      <main className="site-main" id="conteudo">
        <div className="page-transition" key={pathname}>
          <Outlet />
        </div>
      </main>

      <Footer />
    </div>
  );
}

export default Layout;
