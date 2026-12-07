import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { Link, Navigate } from 'react-router'
import { z } from 'zod'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { fieldAria } from '../../components/fieldAria'
import { FormField } from '../../components/FormField'
import { Input } from '../../components/Input'
import { ProblemAlert } from '../../components/ProblemAlert'
import { AuthCard } from './AuthCard'
import { useRegister, useSession } from './hooks'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

const schema = z.object({
  email: z.email({ error: 'Ingresa un email válido' }),
  password: z
    .string()
    .min(12, { error: 'Mínimo 12 caracteres' })
    .max(128, { error: 'Máximo 128 caracteres' }),
})
type RegisterForm = z.infer<typeof schema>

function registerErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.problem?.type === '/problems/registration_invite_only')
      return 'El registro es solo por invitación'
    if (error.status === 409) return 'Ya existe una cuenta con ese email'
    if (error.status === 422) return 'Revisa los datos ingresados'
    if (error.status === 429) return 'Demasiados intentos. Espera un minuto e inténtalo de nuevo.'
  }
  return 'No se pudo crear la cuenta. Inténtalo de nuevo.'
}

function browserTimezone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone
}

export function RegisterPage() {
  useDocumentTitle('Crea tu cuenta')
  const { data: session } = useSession()
  const registerMutation = useRegister()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<RegisterForm>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })

  if (session) return <Navigate to="/" replace />

  const onSubmit = handleSubmit((values) => {
    registerMutation.mutate({ ...values, timezone: browserTimezone() })
  })

  return (
    <AuthCard title="Crea tu cuenta">
      <form noValidate onSubmit={(e) => void onSubmit(e)} className="flex flex-col gap-4">
        <ProblemAlert
          message={registerMutation.isError ? registerErrorMessage(registerMutation.error) : null}
          error={registerMutation.error}
        />
        <FormField id="email" label="Email" error={errors.email?.message}>
          <Input
            type="email"
            autoComplete="email"
            {...fieldAria('email', errors.email?.message)}
            {...register('email')}
          />
        </FormField>
        <FormField
          id="password"
          label="Contraseña"
          error={errors.password?.message}
          hint="Mínimo 12 caracteres. Una frase fácil de recordar funciona bien."
        >
          <Input
            type="password"
            autoComplete="new-password"
            {...fieldAria('password', errors.password?.message, 'hint')}
            {...register('password')}
          />
        </FormField>
        <Button type="submit" loading={registerMutation.isPending}>
          Crear cuenta
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-slate-600">
        ¿Ya tienes cuenta?{' '}
        <Link to="/login" className="font-medium text-emerald-700 hover:underline">
          Iniciar sesión
        </Link>
      </p>
    </AuthCard>
  )
}
