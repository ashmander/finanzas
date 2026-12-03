import { api, ApiError, setCsrfToken, unwrap, type Schemas } from '../../api/client'

export type SessionInfo = Schemas['SessionOut']
export type Registration = Schemas['Registration']
export type Credentials = Schemas['Credentials']

export const sessionQueryKey = ['session'] as const

/** Current session, or null when not logged in. */
export async function fetchSession(): Promise<SessionInfo | null> {
  const { data, response } = await api.GET('/api/v1/me')
  if (response.status === 401) {
    setCsrfToken(null)
    return null
  }
  if (!response.ok || !data) throw new ApiError(response.status, null)
  setCsrfToken(data.csrf_token)
  return data
}

export async function login(credentials: Credentials): Promise<SessionInfo> {
  const session = await unwrap(api.POST('/api/v1/auth/login', { body: credentials }))
  setCsrfToken(session.csrf_token)
  return session
}

export async function register(registration: Registration): Promise<void> {
  await unwrap(api.POST('/api/v1/auth/register', { body: registration }))
}

export async function logout(): Promise<void> {
  try {
    await unwrap(api.POST('/api/v1/auth/logout'))
  } finally {
    setCsrfToken(null)
  }
}
