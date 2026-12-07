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
import { useDataPolicy } from '../legal/api'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

const schema = z.object({
  email: z.email({ error: 'Ingresa un email válido' }),
  password: z
    .string()
    .min(12, { error: 'Mínimo 12 caracteres' })
    .max(128, { error: 'Máximo 128 caracteres' }),
  // Ley 1581: prior, express and informed authorization; never pre-checked (spec 004 FR-015).
  acceptPolicy: z.boolean().refine((accepted) => accepted, {
    error: 'Debes autorizar el tratamiento de tus datos para crear la cuenta',
  }),
})
type RegisterForm = z.infer<typeof schema>

const POLICY_OUTDATED = '/problems/policy_version_outdated'

function registerErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.problem?.type === POLICY_OUTDATED)
      return 'La política de datos cambió. Revísala y vuelve a aceptarla.'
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
  const policy = useDataPolicy()
  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors },
  } = useForm<RegisterForm>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '', acceptPolicy: false },
  })

  if (session) return <Navigate to="/" replace />

  const onSubmit = handleSubmit(({ email, password }) => {
    const version = policy.data?.version
    if (!version) return
    registerMutation.mutate(
      { email, password, timezone: browserTimezone(), accepted_policy_version: version },
      {
        onError: (error) => {
          if (error instanceof ApiError && error.problem?.type === POLICY_OUTDATED) {
            setValue('acceptPolicy', false)
            void policy.refetch()
          }
        },
      },
    )
  })

  const policyError = policy.isError
    ? 'No se pudo cargar la política de datos. Recarga la página.'
    : undefined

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
        <div className="flex flex-col gap-1">
          <div className="flex items-start gap-2">
            <input
              id="acceptPolicy"
              type="checkbox"
              className="mt-1 h-4 w-4 rounded border-slate-300 text-emerald-700 focus:ring-emerald-600"
              aria-invalid={errors.acceptPolicy ? true : undefined}
              aria-describedby={errors.acceptPolicy ? 'acceptPolicy-error' : undefined}
              {...register('acceptPolicy')}
            />
            <label htmlFor="acceptPolicy" className="text-sm text-slate-700">
              Autorizo el tratamiento de mis datos personales según la{' '}
              <Link
                to="/privacidad"
                target="_blank"
                rel="noopener"
                className="font-medium text-emerald-700 hover:underline"
              >
                Política de Tratamiento de Datos
              </Link>
              {policy.data ? ` (versión ${policy.data.version})` : ''}.
            </label>
          </div>
          {(errors.acceptPolicy?.message ?? policyError) && (
            <p id="acceptPolicy-error" className="text-xs text-red-700">
              {errors.acceptPolicy?.message ?? policyError}
            </p>
          )}
        </div>
        <Button type="submit" loading={registerMutation.isPending} disabled={!policy.data}>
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
