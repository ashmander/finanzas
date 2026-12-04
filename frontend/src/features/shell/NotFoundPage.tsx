import { Link } from 'react-router'
import { useDocumentTitle } from '../../lib/useDocumentTitle'

export function NotFoundPage() {
  useDocumentTitle('Página no encontrada')
  return (
    <main className="p-6">
      <h1 className="text-xl font-semibold">Página no encontrada</h1>
      <Link to="/" className="text-emerald-700 hover:underline">
        Volver al inicio
      </Link>
    </main>
  )
}
