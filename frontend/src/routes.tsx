import type { RouteObject } from 'react-router'

import { AccountsPage } from './features/accounts/AccountsPage'
import { AppLayout } from './features/auth/AppLayout'
import { LoginPage } from './features/auth/LoginPage'
import { RegisterPage } from './features/auth/RegisterPage'
import { RequireAuth } from './features/auth/RequireAuth'
import { NewTransactionPage } from './features/transactions/NewTransactionPage'
import { HomePage } from './features/shell/HomePage'
import { NotFoundPage } from './features/shell/NotFoundPage'
import { Root } from './features/shell/Root'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
      {
        element: <RequireAuth />,
        children: [
          {
            element: <AppLayout />,
            children: [
              { index: true, element: <HomePage /> },
              { path: '/accounts', element: <AccountsPage /> },
              { path: '/transactions/new', element: <NewTransactionPage /> },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
