import { NavLink, Outlet, useNavigate } from 'react-router'

import { Button } from '../../components/Button'
import { useLogout, useSession } from './hooks'

const NAV_ITEMS = [
  { to: '/', label: 'Resumen', end: true },
  { to: '/accounts', label: 'Cuentas', end: false },
  { to: '/transactions/new', label: 'Registrar', end: false },
  { to: '/transfers/new', label: 'Transferir', end: false },
  { to: '/voice', label: 'Voz', end: false },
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
      <a
        href="#main"
        onClick={(e) => {
          e.preventDefault()
          document.getElementById('main')?.focus()
        }}
        className="sr-only rounded-md bg-white px-3 py-2 text-sm font-medium text-emerald-800 shadow focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10"
      >
        Saltar al contenido
      </a>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
            <span className="font-semibold text-emerald-700">Finanzas</span>
            <nav aria-label="Principal" className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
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
      <main id="main" tabIndex={-1} className="mx-auto max-w-5xl px-4 py-6 focus:outline-none">
        <Outlet />
      </main>
    </div>
  )
}
