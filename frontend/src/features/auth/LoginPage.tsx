import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useLocation } from 'react-router'
import { z } from 'zod'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { fieldAria } from '../../components/fieldAria'
import { FormField } from '../../components/FormField'
import { Input } from '../../components/Input'
import { ProblemAlert } from '../../components/ProblemAlert'
import { AuthCard } from './AuthCard'
import { useLogin, useSession } from './hooks'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

const schema = z.object({
  email: z.email({ error: 'Ingresa un email válido' }),
  password: z.string().min(1, { error: 'Ingresa tu contraseña' }),
})
type LoginForm = z.infer<typeof schema>

function loginErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401 || error.status === 422) return 'Email o contraseña incorrectos'
    if (error.status === 429) return 'Demasiados intentos. Espera un minuto e inténtalo de nuevo.'
  }
  return 'No se pudo iniciar sesión. Inténtalo de nuevo.'
}

export function LoginPage() {
  useDocumentTitle('Iniciar sesión')
  const { data: session } = useSession()
  const location = useLocation()
  const loginMutation = useLogin()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginForm>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })

  const from = (location.state as { from?: string } | null)?.from ?? '/'
  if (session) return <Navigate to={from} replace />

  const onSubmit = handleSubmit((values) => {
    loginMutation.mutate(values)
  })

  return (
    <AuthCard title="Iniciar sesión">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="flex flex-col gap-4">
        <ProblemAlert
          message={loginMutation.isError ? loginErrorMessage(loginMutation.error) : null}
          error={loginMutation.error}
        />
        <FormField id="email" label="Email" error={errors.email?.message}>
          <Input
            type="email"
            autoComplete="email"
            {...fieldAria('email', errors.email?.message)}
            {...register('email')}
          />
        </FormField>
        <FormField id="password" label="Contraseña" error={errors.password?.message}>
          <Input
            type="password"
            autoComplete="current-password"
            {...fieldAria('password', errors.password?.message)}
            {...register('password')}
          />
        </FormField>
        <Button type="submit" loading={loginMutation.isPending}>
          Entrar
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-600">
        ¿No tienes cuenta?{' '}
        <Link to="/register" className="font-medium text-emerald-700 hover:underline">
          Crear una cuenta
        </Link>
      </p>
    </AuthCard>
  )
}
