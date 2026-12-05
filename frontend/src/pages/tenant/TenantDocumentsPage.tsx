import React, { useState, useEffect } from 'react'
import { FileText, Upload, Trash2, Plus } from 'lucide-react'
import { documentApi, getApiErrorMessage } from '../../api/client'
import { DocumentActions } from '../../components/documents/DocumentPreviewButton'
import type { SharedDocument } from '../../types'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { EmptyState, ErrorState, Modal, SkeletonCard, formatDate } from '../../components/ui'

const DOCUMENT_CATEGORIES: Record<string, string> = {
  kyc: 'Identity proof',
  agreement: 'Rental agreement',
  payment: 'Payment proof',
  receipt: 'Payment receipt',
  tenant: 'Tenant document',
  other: 'Other',
}

export default function TenantDocumentsPage() {
  const [documents, setDocuments] = useState<SharedDocument[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(false)
  const [showUploadModal, setShowUploadModal] = useState(false)

  const load = async () => {
    setIsLoading(true)
    setError(false)
    try {
      const res = await documentApi.list()
      setDocuments(res.data.data || [])
    } catch {
      setError(true)
    } finally {
      setIsLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  return (
    <MobilePage
      role="tenant"
      header={
        <MobileHeader
          title="My Documents"
          showBack
          rightAction={
            <button
              className="btn btn-primary btn-sm"
              onClick={() => setShowUploadModal(true)}
              style={{ gap: '0.25rem' }}
            >
              <Plus size={16} /> Upload
            </button>
          }
        />
      }
    >
      {/* Desktop Header */}
      <div className="module-header hidden-mobile">
        <div className="module-header-info">
          <h1 className="module-header-title">My Documents ({documents.length})</h1>
          <p className="module-header-subtitle">
            Access your rental agreements, KYC records, and uploaded verification files
          </p>
        </div>
        <div className="module-header-action">
          <button
            className="btn btn-primary"
            onClick={() => setShowUploadModal(true)}
            style={{ gap: '0.375rem' }}
          >
            <Upload size={16} /> Upload Document
          </button>
        </div>
      </div>

      {isLoading ? (
        <div className="cards-grid">
          {Array.from({ length: 4 }).map((_, i) => <SkeletonCard key={i} />)}
        </div>
      ) : error ? (
        <ErrorState onRetry={load} />
      ) : documents.length === 0 ? (
        <EmptyState
          icon={<FileText size={36} />}
          title="No documents uploaded yet"
          description="Upload your identity proof (Aadhaar, PAN, Passport) or lease files for secure storage."
          action={
            <button className="btn btn-primary" onClick={() => setShowUploadModal(true)}>
              <Upload size={16} /> Upload Document
            </button>
          }
        />
      ) : (
        <div className="cards-grid">
          {documents.map((doc) => (
            <DocumentCard key={doc.id} doc={doc} onDeleted={load} />
          ))}
        </div>
      )}

      {showUploadModal && (
        <UploadDocumentModal
          onClose={() => setShowUploadModal(false)}
          onUploaded={() => {
            setShowUploadModal(false)
            load()
          }}
        />
      )}
    </MobilePage>
  )
}

function DocumentCard({ doc, onDeleted }: { doc: SharedDocument; onDeleted: () => void }) {
  const [isDeleting, setIsDeleting] = useState(false)

  const handleDelete = async () => {
    if (!confirm(`Are you sure you want to delete "${doc.name}"?`)) return
    setIsDeleting(true)
    try {
      await documentApi.delete(doc.id)
      onDeleted()
    } catch {
      alert('Failed to delete document')
    } finally {
      setIsDeleting(false)
    }
  }

  const formatSize = (bytes: number) => {
    if (!bytes) return '0 KB'
    const kb = bytes / 1024
    if (kb < 1024) return `${kb.toFixed(1)} KB`
    return `${(kb / 1024).toFixed(1)} MB`
  }

  return (
    <div
      className="card card-hover"
      style={{
        padding: '1.125rem',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        height: '100%',
        minHeight: 155,
      }}
    >
      <div>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.75rem', marginBottom: '0.75rem' }}>
          <div
            style={{
              width: 40,
              height: 40,
              borderRadius: '0.5rem',
              backgroundColor: 'rgb(var(--info-light))',
              color: 'rgb(var(--info-foreground))',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <FileText size={20} />
          </div>
          <div style={{ minWidth: 0, flex: 1 }}>
            <h3
              style={{
                fontWeight: 700,
                fontSize: '0.9375rem',
                margin: 0,
                color: 'rgb(var(--foreground))',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
              title={doc.name}
            >
              {doc.name}
            </h3>
            <span
              style={{
                fontSize: '0.6875rem',
                padding: '0.125rem 0.375rem',
                backgroundColor: 'rgb(var(--secondary))',
                color: '#475569',
                borderRadius: '0.25rem',
                textTransform: 'uppercase',
                fontWeight: 600,
                letterSpacing: '0.03em',
                display: 'inline-block',
                marginTop: '0.25rem',
              }}
            >
              {DOCUMENT_CATEGORIES[doc.entity_type] ?? doc.entity_type.replace(/_/g, ' ')}
            </span>
          </div>
        </div>

        <div style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', display: 'flex', gap: '0.875rem', marginBottom: '0.75rem' }}>
          <span>{formatSize(doc.size)}</span>
          <span>•</span>
          <span>{formatDate(doc.created_at)}</span>
        </div>
      </div>

      <div
        style={{
          borderTop: '1px solid rgb(var(--border))',
          paddingTop: '0.625rem',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '0.5rem',
        }}
      >
        <DocumentActions id={doc.id} name={doc.name} originalFilename={doc.original_filename} />
        {doc.uploaded_by_role === 'tenant' && (
          <button
            onClick={handleDelete}
            disabled={isDeleting}
            className="btn btn-secondary btn-sm"
            style={{ color: '#EF4444', padding: '0.3rem 0.5rem' }}
            title="Delete document"
          >
            <Trash2 size={13} />
          </button>
        )}
      </div>
    </div>
  )
}

function UploadDocumentModal({
  onClose,
  onUploaded,
}: {
  onClose: () => void
  onUploaded: () => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [docType, setDocType] = useState('kyc')
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!file) return

    setIsUploading(true)
    setError('')
    const formData = new FormData()
    formData.append('file', file)
    formData.append('name', name.trim() || file.name)
    formData.append('entity_type', docType)
    formData.append('entity_id', 'self')

    try {
      await documentApi.upload(formData)
      onUploaded()
    } catch (err) {
      setError(getApiErrorMessage(err, 'Could not upload this document. Try again.'))
    } finally {
      setIsUploading(false)
    }
  }

  return (
    <Modal isOpen onClose={() => { if (!isUploading) onClose() }} title="Upload a document">
      <form onSubmit={handleSubmit} className="account-form">
        <p className="account-note">Your property owner can view the files you upload here.</p>
        <div className="account-field">
          <label className="input-label" htmlFor="tenant-document-name">Document name (optional)</label>
          <input
            id="tenant-document-name"
            className="input"
            type="text"
            placeholder="e.g. Identity proof"
            value={name}
            onChange={event => setName(event.target.value)}
          />
        </div>
        <div className="account-field">
          <label className="input-label" htmlFor="tenant-document-category">Document category</label>
          <select
            id="tenant-document-category"
            className="input"
            value={docType}
            onChange={event => setDocType(event.target.value)}
          >
            <option value="kyc">Identity proof</option>
            <option value="agreement">Rental agreement</option>
            <option value="receipt">Payment receipt</option>
            <option value="other">Other</option>
          </select>
        </div>
        <div className="account-field">
          <label className="input-label" htmlFor="tenant-document-file">File</label>
          <input
            id="tenant-document-file"
            className="input"
            type="file"
            required
            accept=".pdf,.jpg,.jpeg,.png,.docx"
            aria-describedby="tenant-document-file-types"
            onChange={event => setFile(event.target.files?.[0] ?? null)}
          />
          <p id="tenant-document-file-types" className="input-hint">PDF, JPG, PNG, or DOCX up to 10 MB.</p>
        </div>
        {error && <p className="account-error" role="alert">{error}</p>}
        <div className="tenant-dialog-actions">
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={isUploading}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={isUploading || !file}>
            <Upload size={16} aria-hidden="true" />
            {isUploading ? 'Uploading…' : 'Upload'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
