import { Link } from 'react-router'

import { ProblemAlert } from '../../components/ProblemAlert'
import { useDocumentTitle } from '../../lib/useDocumentTitle'
import { useDataPolicy } from './api'

const dateFormat = new Intl.DateTimeFormat('es-CO', { dateStyle: 'long', timeZone: 'UTC' })

/** Public page (no session): Política de Tratamiento de Datos (spec 004 US4, FR-017). */
export function PolicyPage() {
  useDocumentTitle('Política de Tratamiento de Datos')
  const { data: policy, error, isPending } = useDataPolicy()

  return (
    <main className="min-h-svh bg-slate-50 px-4 py-8">
      <article className="mx-auto max-w-2xl rounded-xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <p className="mb-1 text-sm font-semibold tracking-wide text-emerald-700">Finanzas</p>
        <h1 className="mb-2 text-2xl font-semibold text-slate-900">
          Política de Tratamiento de Datos
        </h1>
        {isPending && <p className="text-slate-600">Cargando…</p>}
        <ProblemAlert
          message={error ? 'No se pudo cargar la política. Inténtalo de nuevo.' : null}
          error={error}
        />
        {policy && (
          <>
            <p className="mb-6 text-sm text-slate-600">
              Versión {policy.version} · vigente desde{' '}
              {dateFormat.format(new Date(`${policy.effective_date}T00:00:00Z`))}
            </p>
            {policy.sections.map((section) => (
              <section key={section.id} className="mb-5">
                <h2 className="mb-2 text-lg font-semibold text-slate-900">{section.title}</h2>
                {section.paragraphs.map((paragraph) => (
                  <p key={paragraph} className="mb-2 text-slate-700">
                    {paragraph}
                  </p>
                ))}
              </section>
            ))}
            <section className="mb-5">
              <h2 className="mb-2 text-lg font-semibold text-slate-900">Proveedores y países</h2>
              <ul className="list-disc pl-5 text-slate-700">
                {policy.processors.map((processor) => (
                  <li key={processor.name}>
                    {processor.name} ({processor.country}): {processor.purpose}
                  </li>
                ))}
              </ul>
            </section>
            <p className="text-sm text-slate-600">
              Responsable: {policy.controller.name} · {policy.controller.contact}
            </p>
          </>
        )}
        <p className="mt-6 text-sm">
          <Link to="/register" className="font-medium text-emerald-700 hover:underline">
            Volver al registro
          </Link>
        </p>
      </article>
    </main>
  )
}
