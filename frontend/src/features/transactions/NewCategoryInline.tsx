import { useState } from 'react'

import { ApiError } from '../../api/client'
import { Button } from '../../components/Button'
import { Input } from '../../components/Input'
import type { Category, CategoryKind } from './api'
import { useCreateCategory } from './hooks'

interface NewCategoryInlineProps {
  kind: CategoryKind
  onCreated: (category: Category) => void
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) return 'Ya existe esa categoría'
  if (error instanceof ApiError && error.status === 422)
    return 'Nombre inválido (1 a 40 caracteres)'
  return 'No se pudo crear la categoría'
}

/** Create an own category without leaving the transaction form (FR-009). */
export function NewCategoryInline({ kind, onCreated }: NewCategoryInlineProps) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const createMutation = useCreateCategory()

  if (!open) {
    return (
      <Button
        variant="secondary"
        className="self-start"
        onClick={() => {
          setOpen(true)
        }}
      >
        Nueva categoría
      </Button>
    )
  }

  const submit = () => {
    const trimmed = name.trim()
    if (!trimmed) return
    createMutation.mutate(
      { name: trimmed, kind },
      {
        onSuccess: (category) => {
          onCreated(category)
          setName('')
          setOpen(false)
        },
      },
    )
  }

  const error = createMutation.isError ? errorMessage(createMutation.error) : undefined
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor="new-category" className="text-sm font-medium text-slate-800">
        Nombre de la categoría
      </label>
      <div className="flex gap-2">
        <Input
          id="new-category"
          value={name}
          maxLength={40}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? 'new-category-error' : undefined}
          onChange={(e) => {
            setName(e.target.value)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              submit()
            }
          }}
        />
        <Button loading={createMutation.isPending} onClick={submit}>
          Agregar
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setOpen(false)
          }}
        >
          Cancelar
        </Button>
      </div>
      {error && (
        <p id="new-category-error" className="text-xs text-red-700">
          {error}
        </p>
      )}
    </div>
  )
}
