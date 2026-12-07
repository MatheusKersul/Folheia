import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from 'react-router-dom';

import './App.css';

import AdminDashboard from './AdminDashboard';
import { AuthProvider } from './auth/AuthProvider';
import AdminRoute from './components/AdminRoute';
import Layout from './components/Layout';
import ProtectedRoute from './components/ProtectedRoute';
import AdminFontes from './pages/AdminFontes';
import AdminModeracao from './pages/AdminModeracao';
import Biblioteca from './pages/Biblioteca';
import Cadastro from './pages/Cadastro';
import Home from './pages/Home';
import Login from './pages/Login';
import NotFound from './pages/NotFound';
import Perfil from './pages/Perfil';
import ScraperAmazon from './pages/ScraperAmazon';
import Teste_reader from './pages/Teste_reader';
import { ToastProvider } from './ui/ToastProvider';

function AdminPage() {
  const navigate = useNavigate();

  return <AdminDashboard onVoltar={() => navigate('/')} />;
}

function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <BrowserRouter>
          <Routes>
            <Route
              path="/admin"
              element={
                <AdminRoute>
                  <AdminPage />
                </AdminRoute>
              }
            />
            <Route
              path="/admin/fontes"
              element={
                <AdminRoute>
                  <AdminFontes />
                </AdminRoute>
              }
            />
            <Route
              path="/admin/moderacao"
              element={
                <AdminRoute>
                  <AdminModeracao />
                </AdminRoute>
              }
            />

            <Route element={<Layout />}>
              <Route index element={<Home />} />
              <Route path="login" element={<Login />} />
              <Route path="/leitor" element={<Teste_reader />} />
              <Route path="cadastro" element={<Cadastro />} />
              <Route
                path="biblioteca"
                element={
                  <ProtectedRoute>
                    <Biblioteca />
                  </ProtectedRoute>
                }
              />
              <Route
                path="perfil"
                element={
                  <ProtectedRoute>
                    <Perfil />
                  </ProtectedRoute>
                }
              />
              <Route
                path="scraper"
                element={
                  <ProtectedRoute>
                    <ScraperAmazon />
                  </ProtectedRoute>
                }
              />
              <Route path="404" element={<NotFound />} />
              <Route path="*" element={<Navigate to="/404" replace />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ToastProvider>
    </AuthProvider>
  );
}

export default App;
