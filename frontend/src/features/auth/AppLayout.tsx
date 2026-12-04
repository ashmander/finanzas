import { NavLink, Outlet, useNavigate } from 'react-router'

import { Button } from '../../components/Button'
import { useLogout, useSession } from './hooks'

const NAV_ITEMS = [
  { to: '/', label: 'Resumen', end: true },
  { to: '/accounts', label: 'Cuentas', end: false },
  { to: '/transactions/new', label: 'Registrar', end: false },
  { to: '/transfers/new', label: 'Transferir', end: false },
]

export function AppLayout() {
  const { data: session } = useSession()
  const logoutMutation = useLogout()
  const navigate = useNavigate()

  const handleLogout = () => {
    logoutMutation.mutate(undefined, {
      onSettled: () => {
        void navigate('/login', { replace: true })
      },
    })
  }

  return (
    <div className="min-h-svh bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-6">
            <span className="font-semibold text-emerald-700">Finanzas</span>
            <nav aria-label="Principal" className="flex gap-4 text-sm">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    isActive ? 'font-medium text-slate-900' : 'text-slate-600 hover:text-slate-900'
                  }
                >
                  {item.label}
                </NavLink>
              ))}
            </nav>
          </div>
          <div className="flex items-center gap-3 text-sm">
            <span className="text-slate-600">{session?.user.email}</span>
            <Button variant="secondary" onClick={handleLogout} loading={logoutMutation.isPending}>
              Cerrar sesión
            </Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
