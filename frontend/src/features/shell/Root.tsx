import { Outlet } from 'react-router'

import { useSessionExpiry } from '../auth/hooks'

export function Root() {
  useSessionExpiry()
  return <Outlet />
}
