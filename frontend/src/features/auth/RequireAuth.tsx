import { Navigate, Outlet, useLocation } from 'react-router'

import { useSession } from './hooks'

/** Gate for authenticated routes: redirects to /login, remembering where the user was going. */
export function RequireAuth() {
  const { data: session, isPending } = useSession()
  const location = useLocation()

  if (isPending) {
    return (
      <p role="status" className="p-6 text-sm text-slate-500">
        Cargando…
      </p>
    )
  }
  if (!session) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return <Outlet />
}
