import { useEffect, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { ExternalLink, Eye, FileWarning, LoaderCircle, X } from 'lucide-react'
import { documentApi } from '../../api/client'
import { DocumentDownloadButton, type DocumentFile } from './DocumentDownloadButton'
import './document-preview.css'

type PreviewState =
  | { kind: 'loading' | 'unavailable' }
  | { kind: 'image' | 'pdf'; url: string }
  | { kind: 'text'; text: string }

const IMAGE_TYPES = new Set(['image/jpeg', 'image/jpg', 'image/png'])

export function DocumentActions(file: DocumentFile) {
  return (
    <div className="document-actions">
      <Dialog.Root>
        <Dialog.Trigger asChild>
          <button type="button" className="btn btn-secondary btn-sm" aria-label={`View ${file.name}`}>
            <Eye size={15} aria-hidden="true" />
            View
          </button>
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="modal-overlay document-preview-overlay">
            <Dialog.Content className="modal document-preview-dialog">
              <DocumentPreview {...file} />
            </Dialog.Content>
          </Dialog.Overlay>
        </Dialog.Portal>
      </Dialog.Root>
      <DocumentDownloadButton {...file} />
    </div>
  )
}

function DocumentPreview(file: DocumentFile) {
  const [preview, setPreview] = useState<PreviewState>({ kind: 'loading' })
  const { id, name, originalFilename } = file

  useEffect(() => {
    const controller = new AbortController()
    let objectUrl: string | undefined

    async function loadPreview() {
      try {
        const { data } = await documentApi.preview(id, controller.signal)
        const type = data.type.split(';', 1)[0]
        if (type === 'text/plain') {
          const text = await data.text()
          if (!controller.signal.aborted) setPreview({ kind: 'text', text })
        } else if (!controller.signal.aborted) {
          if (type === 'application/pdf' || IMAGE_TYPES.has(type)) {
            objectUrl = URL.createObjectURL(data)
            setPreview({ kind: type === 'application/pdf' ? 'pdf' : 'image', url: objectUrl })
          } else {
            setPreview({ kind: 'unavailable' })
          }
        }
      } catch {
        if (!controller.signal.aborted) setPreview({ kind: 'unavailable' })
      }
    }

    void loadPreview()
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [id])

  return (
    <>
      <header className="document-preview-header">
        <div>
          <Dialog.Title className="document-preview-title">{name}</Dialog.Title>
          <Dialog.Description className="document-preview-filename">
            {originalFilename && originalFilename !== name ? originalFilename : 'Document preview'}
          </Dialog.Description>
        </div>
        <Dialog.Close asChild>
          <button type="button" className="btn btn-ghost btn-icon" aria-label="Close document preview">
            <X size={20} aria-hidden="true" />
          </button>
        </Dialog.Close>
      </header>
      <div className="document-preview-body">
        {preview.kind === 'loading' && (
          <div className="document-preview-status" role="status">
            <LoaderCircle size={24} className="animate-spin" aria-hidden="true" />
            Loading preview…
          </div>
        )}
        {preview.kind === 'unavailable' && (
          <div className="document-preview-status" role="status">
            <FileWarning size={24} aria-hidden="true" />
            Preview unavailable. Download the original to open it.
          </div>
        )}
        {preview.kind === 'image' && <img className="document-preview-image" src={preview.url} alt={name} />}
        {preview.kind === 'pdf' && <iframe className="document-preview-pdf" src={preview.url} title={`PDF preview of ${name}`} />}
        {preview.kind === 'text' && (
          <div className="document-preview-text">
            <p className="document-preview-filename">Word document · Text preview</p>
            <pre>{preview.text || 'No text found. Download the original to see the full document.'}</pre>
          </div>
        )}
      </div>
      <footer className="document-preview-footer">
        {preview.kind === 'pdf' && (
          <a className="btn btn-secondary btn-sm" href={preview.url} target="_blank" rel="noopener noreferrer">
            <ExternalLink size={15} aria-hidden="true" />
            Open PDF
          </a>
        )}
        <DocumentDownloadButton {...file} label="Download original" />
      </footer>
    </>
  )
}
