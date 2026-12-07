import type { RouteObject } from 'react-router'

import { AccountsPage } from './features/accounts/AccountsPage'
import { AppLayout } from './features/auth/AppLayout'
import { LoginPage } from './features/auth/LoginPage'
import { RegisterPage } from './features/auth/RegisterPage'
import { RequireAuth } from './features/auth/RequireAuth'
import { PolicyPage } from './features/legal/PolicyPage'
import { AccountHistoryPage } from './features/transactions/AccountHistoryPage'
import { TransferPage } from './features/transfers/TransferPage'
import { NewTransactionPage } from './features/transactions/NewTransactionPage'
import { NotFoundPage } from './features/shell/NotFoundPage'
import { Root } from './features/shell/Root'
import { SummaryPage } from './features/summary/SummaryPage'
import { VoiceRecorderPage } from './features/voice/VoiceRecorder'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/login', element: <LoginPage /> },
      { path: '/register', element: <RegisterPage /> },
      { path: '/privacidad', element: <PolicyPage /> },
      {
        element: <RequireAuth />,
        children: [
          {
            element: <AppLayout />,
            children: [
              { index: true, element: <SummaryPage /> },
              { path: '/accounts', element: <AccountsPage /> },
              { path: '/accounts/:accountId', element: <AccountHistoryPage /> },
              { path: '/transactions/new', element: <NewTransactionPage /> },
              { path: '/transfers/new', element: <TransferPage /> },
              { path: '/voice', element: <VoiceRecorderPage /> },
            ],
          },
        ],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
