import React, { useState, useEffect } from 'react'
import { FileText, Upload, Trash2, Plus, Search, Folder } from 'lucide-react'
import { documentApi, getApiErrorMessage } from '../../api/client'
import { DocumentDownloadButton } from '../../components/documents/DocumentDownloadButton'
import { useToast } from '../../contexts/ToastContext'
import type { SharedDocument } from '../../types'
import { MobilePage } from '../../components/layout/AppShell'
import { MobileHeader } from '../../components/navigation'
import { ConfirmDialog, EmptyState, ErrorState, SkeletonCard, formatDate } from '../../components/ui'

const DOCUMENT_FILTERS = [
  { value: 'all', label: 'All files' },
  { value: 'tenant-uploads', label: 'Tenant uploads' },
  { value: 'agreement', label: 'Agreements' },
  { value: 'kyc', label: 'Tenant KYC' },
  { value: 'property', label: 'Property deeds' },
  { value: 'invoice', label: 'Bills & invoices' },
] as const

const CATEGORY_LABELS: Record<string, string> = {
  agreement: 'Agreement',
  invoice: 'Invoice',
  kyc: 'Tenant KYC',
  other: 'General file',
  payment: 'Payment document',
  property: 'Property document',
  tenant: 'Tenant document',
}

function categoryLabel(type: string) {
  return (CATEGORY_LABELS[type] ?? type.replace(/[_-]/g, ' ')) || 'Document'
}

export default function OwnerDocumentsPage() {
  const [documents, setDocuments] = useState<SharedDocument[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState(false)
  const [search, setSearch] = useState('')
  const [selectedType, setSelectedType] = useState<typeof DOCUMENT_FILTERS[number]['value']>('all')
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

  const query = search.trim().toLowerCase()
  const filteredDocs = documents.filter(document => {
    const matchesType = selectedType === 'all' || (
      selectedType === 'tenant-uploads' ? document.uploaded_by_role === 'tenant' : document.entity_type === selectedType
    )
    return matchesType && [document.name, document.original_filename, document.tenant_name, categoryLabel(document.entity_type)]
      .some(value => value?.toLowerCase().includes(query))
  })

  return (
    <MobilePage
      role="owner"
      header={
        <MobileHeader
          title="Document Repository"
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
          <h1 className="module-header-title">Document Repository ({documents.length})</h1>
          <p className="module-header-subtitle">
            Manage property files and review documents submitted by tenants.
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

      {/* Filter and Search Bar */}
      <div style={{ display: 'flex', gap: '0.75rem', marginBottom: '1rem', flexWrap: 'wrap' }}>
        <div style={{ position: 'relative', flex: '1 1 16rem', minWidth: 0 }}>
          <Search
            size={18}
            style={{
              position: 'absolute',
              left: 14,
              top: '50%',
              transform: 'translateY(-50%)',
              color: 'rgb(var(--muted-foreground))',
              pointerEvents: 'none',
            }}
          />
          <input
            type="search"
            className="input"
            style={{ paddingLeft: 44 }}
            aria-label="Search documents"
            placeholder="Search by document or tenant…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div role="group" aria-label="Document filters" style={{ display: 'flex', gap: '0.5rem', overflowX: 'auto', paddingBottom: '0.25rem' }}>
          {DOCUMENT_FILTERS.map(cat => (
            <button
              key={cat.value}
              type="button"
              aria-pressed={selectedType === cat.value}
              onClick={() => setSelectedType(cat.value)}
              className={`btn btn-sm ${selectedType === cat.value ? 'btn-primary' : 'btn-secondary'}`}
              style={{ fontSize: '0.8125rem', whiteSpace: 'nowrap' }}
            >
              {cat.label}
            </button>
          ))}
        </div>
      </div>

      <div style={{ marginBottom: '0.875rem', fontSize: '0.8125rem', color: 'rgb(var(--muted-foreground))', display: 'flex', justifyContent: 'space-between' }}>
        <span>Showing {filteredDocs.length} of {documents.length} document{documents.length !== 1 ? 's' : ''}</span>
      </div>

      {isLoading ? (
        <div className="cards-grid">
          {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
        </div>
      ) : error ? (
        <ErrorState onRetry={load} />
      ) : filteredDocs.length === 0 ? (
        <EmptyState
          icon={<Folder size={36} />}
          title="No documents found"
          description={query ? 'Try a different document or tenant name.' : selectedType === 'tenant-uploads'
            ? 'Documents submitted by tenants will appear here.'
            : 'No files are available in this view.'}
          action={selectedType === 'all' && !query && (
            <button className="btn btn-primary" onClick={() => setShowUploadModal(true)}>
              <Upload size={16} aria-hidden="true" /> Upload Document
            </button>
          )}
        />
      ) : (
        <div className="cards-grid">
          {filteredDocs.map((doc) => (
            <OwnerDocumentCard key={doc.id} doc={doc} onDeleted={load} />
          ))}
        </div>
      )}

      {showUploadModal && (
        <OwnerUploadModal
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

function OwnerDocumentCard({ doc, onDeleted }: { doc: SharedDocument; onDeleted: () => void }) {
  const { error, success } = useToast()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [isDeleting, setIsDeleting] = useState(false)
  const tenantUpload = doc.uploaded_by_role === 'tenant'
  const kb = (doc.size || 0) / 1024
  const fileSize = kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb.toFixed(1)} KB`

  const handleDelete = async () => {
    setIsDeleting(true)
    try {
      await documentApi.delete(doc.id)
      setConfirmDelete(false)
      success('Document deleted')
      onDeleted()
    } catch (err) {
      error(getApiErrorMessage(err, 'Could not delete this document.'))
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <article className="card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between', gap: '1rem', padding: '1.125rem', minWidth: 0 }}>
      <div>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: '0.75rem' }}>
          <span className="portal-brand-logo" aria-hidden="true">
            <FileText size={20} />
          </span>
          <div style={{ minWidth: 0, flex: 1 }}>
            <h3 style={{ fontWeight: 750, fontSize: '0.9375rem', overflowWrap: 'anywhere' }}>
              {doc.name}
            </h3>
            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.375rem', marginTop: '0.375rem' }}>
              <span className="badge" style={{ background: 'rgb(var(--secondary))', color: 'rgb(var(--muted-foreground))' }}>
                {categoryLabel(doc.entity_type)}
              </span>
              {tenantUpload && (
                <span className="badge" style={{ background: 'rgb(var(--accent))', color: 'rgb(var(--accent-foreground))' }}>
                  Tenant upload
                </span>
              )}
            </div>
          </div>
        </div>

        {(doc.tenant_name || tenantUpload) && (
          <p className="text-sm" style={{ marginTop: '0.75rem', color: 'rgb(var(--foreground))', overflowWrap: 'anywhere' }}>
            {tenantUpload ? 'Submitted by ' : 'Tenant '}
            <strong>{doc.tenant_name || 'tenant'}</strong>
          </p>
        )}
        <div style={{ fontSize: '0.75rem', color: 'rgb(var(--muted-foreground))', display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '0.5rem' }}>
          <span>{fileSize}</span>
          <span aria-hidden="true">·</span>
          <span>{formatDate(doc.created_at)}</span>
        </div>
      </div>

      <div style={{ borderTop: '1px solid rgb(var(--border))', paddingTop: '0.75rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
        <DocumentDownloadButton id={doc.id} name={doc.name} filename={doc.original_filename || doc.filename} className="btn btn-secondary btn-sm" />
        <button
          type="button"
          onClick={() => setConfirmDelete(true)}
          className="btn btn-secondary btn-sm"
          style={{ color: 'rgb(var(--danger-foreground))', minWidth: 44, minHeight: 44 }}
          title="Delete document"
          aria-label={`Delete ${doc.name}`}
        >
          <Trash2 size={16} aria-hidden="true" />
        </button>
      </div>
      {confirmDelete && (
        <ConfirmDialog
          isOpen
          onClose={() => { if (!isDeleting) setConfirmDelete(false) }}
          onConfirm={handleDelete}
          title="Delete document?"
          message={`“${doc.name}” will be removed from the document repository.`}
          confirmLabel="Delete document"
          isDestructive
          isLoading={isDeleting}
        />
      )}
    </article>
  )
}

function OwnerUploadModal({
  onClose,
  onUploaded,
}: {
  onClose: () => void
  onUploaded: () => void
}) {
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [docType, setDocType] = useState('property')
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState('')

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!file) {
      setError('Please select a file to upload')
      return
    }

    setIsUploading(true)
    setError('')

    const formData = new FormData()
    formData.append('file', file)
    formData.append('name', name.trim() || file.name)
    formData.append('entity_type', docType)
    formData.append('entity_id', 'general')

    try {
      await documentApi.upload(formData)
      onUploaded()
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to upload document'))
    } finally {
      setIsUploading(false)
    }
  }

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(15, 23, 42, 0.6)',
        backdropFilter: 'blur(4px)',
        zIndex: 9999,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '1rem',
      }}
      onClick={onClose}
    >
      <div
        className="card"
        style={{
          width: '100%',
          maxWidth: '480px',
          backgroundColor: 'rgb(var(--card))',
          borderRadius: '1rem',
          padding: '1.5rem',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        <h2 style={{ fontSize: '1.125rem', fontWeight: 700, margin: '0 0 0.25rem 0', color: 'rgb(var(--foreground))' }}>
          Upload Document
        </h2>
        <p style={{ fontSize: '0.8125rem', color: 'rgb(var(--muted-foreground))', margin: '0 0 1.25rem 0' }}>
          Upload lease agreements, KYC papers, property blueprints or expense receipts
        </p>

        {error && (
          <div style={{ padding: '0.75rem', backgroundColor: '#FEF2F2', border: '1px solid #FCA5A5', color: '#991B1B', borderRadius: '0.5rem', fontSize: '0.8125rem', marginBottom: '1rem' }}>
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div>
            <label className="label" style={{ fontWeight: 600, fontSize: '0.8125rem', marginBottom: '0.25rem', display: 'block' }}>
              Document Title *
            </label>
            <input
              type="text"
              className="input"
              required
              placeholder="e.g. Master Lease Template 2026"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          <div>
            <label className="label" style={{ fontWeight: 600, fontSize: '0.8125rem', marginBottom: '0.25rem', display: 'block' }}>
              Document Category
            </label>
            <select
              className="input"
              value={docType}
              onChange={(e) => setDocType(e.target.value)}
            >
              <option value="property">Property Document / Blueprint</option>
              <option value="agreement">Rental Agreement</option>
              <option value="kyc">Tenant KYC / ID</option>
              <option value="invoice">Expense / Maintenance Invoice</option>
              <option value="other">General File</option>
            </select>
          </div>

          <div>
            <label className="label" style={{ fontWeight: 600, fontSize: '0.8125rem', marginBottom: '0.25rem', display: 'block' }}>
              Select File * (PDF, Images, DOCX - Max 10MB)
            </label>
            <input
              type="file"
              className="input"
              required
              accept=".pdf,.jpg,.jpeg,.png,.docx"
              onChange={(e) => {
                if (e.target.files?.[0]) {
                  setFile(e.target.files[0])
                  if (!name) setName(e.target.files[0].name.replace(/\.[^/.]+$/, ''))
                }
              }}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '0.5rem' }}>
            <button type="button" className="btn btn-secondary" onClick={onClose} disabled={isUploading}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={isUploading} style={{ gap: '0.375rem' }}>
              {isUploading ? 'Uploading...' : <><Upload size={16} /> Upload Document</>}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
