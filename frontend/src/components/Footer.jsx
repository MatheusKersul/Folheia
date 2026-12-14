import { ArrowUp, ExternalLink } from 'lucide-react';
import { Link } from 'react-router-dom';

import Brand from './Brand';

function voltarAoTopo() {
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function Footer() {
  return (
    <footer className="site-footer">
      <div className="site-footer__bar">
        <div className="site-footer__brand-inline">
          <Brand tagline={false} />
          <span className="site-footer__copy">
            © {new Date().getFullYear()} • Sistemas Distribuídos
          </span>
        </div>

        <nav className="site-footer__links" aria-label="Links do rodapé">
          <Link to="/">Catálogo</Link>
          <Link to="/scraper">Comparar preços</Link>
          <Link to="/leitor">Leitor</Link>
          <Link to="/biblioteca">Biblioteca</Link>
          <Link to="/admin">Admin</Link>
          <a
            href="https://github.com/MatheusKersul/Folheia"
            target="_blank"
            rel="noreferrer"
          >
            GitHub
            <ExternalLink size={11} aria-hidden="true" />
          </a>
        </nav>

        <button type="button" className="back-to-top" onClick={voltarAoTopo}>
          <ArrowUp size={13} aria-hidden="true" />
          Topo
        </button>
      </div>
    </footer>
  );
}

export default Footer;
