import { Navigate, useLocation } from 'react-router-dom';

import { useAuth } from '../auth/useAuth';

function AdminRoute({ children }) {
  const { autenticado, usuario } = useAuth();
  const location = useLocation();

  if (!autenticado) {
    return (
      <Navigate to="/login" replace state={{ from: location.pathname }} />
    );
  }

  if ((usuario?.permissoes || 'usuario') !== 'admin') {
    return <Navigate to="/404" replace />;
  }

  return children;
}

export default AdminRoute;
