import { useState } from 'react'
import { Download } from 'lucide-react'
import { documentApi } from '../../api/client'
import { useToast } from '../../contexts/ToastContext'

const FILE_EXTENSIONS: Record<string, string> = {
  'application/pdf': '.pdf',
  'image/jpeg': '.jpg',
  'image/jpg': '.jpg',
  'image/png': '.png',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
}

export interface DocumentFile {
  id: string
  name: string
  originalFilename?: string | null
}

function filenameFromDisposition(header: unknown) {
  if (typeof header !== 'string') return undefined
  const encoded = /(?:^|;)\s*filename\*=utf-8'[^']*'([^;]+)/i.exec(header)?.[1]
  if (encoded) {
    try {
      return decodeURIComponent(encoded.trim())
    } catch {
      // Use the plain filename if the encoded value is malformed.
    }
  }
  return /(?:^|;)\s*filename="([^"]*)"/i.exec(header)?.[1] ||
    /(?:^|;)\s*filename=([^;]+)/i.exec(header)?.[1]?.trim()
}

export function DocumentDownloadButton({
  id,
  name,
  originalFilename,
  label = 'Download',
}: DocumentFile & { label?: string }) {
  const [downloading, setDownloading] = useState(false)
  const { error } = useToast()

  async function download() {
    setDownloading(true)
    try {
      const { data, headers } = await documentApi.download(id)
      const extension = FILE_EXTENSIONS[data.type] || ''
      const fallbackName = name.trim() || 'Document'
      const fallback = fallbackName.toLowerCase().endsWith(extension) ? fallbackName : fallbackName + extension
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = filenameFromDisposition(headers['content-disposition']) || originalFilename || fallback
      document.body.appendChild(link)
      try {
        link.click()
      } finally {
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    } catch {
      error('Could not download this file. Please try again.')
    } finally {
      setDownloading(false)
    }
  }

  return (
    <button
      type="button"
      className="btn btn-secondary btn-sm"
      onClick={download}
      disabled={downloading}
      aria-label={`${label} ${name}`}
    >
      <Download size={15} aria-hidden="true" />
      {downloading ? 'Downloading…' : label}
    </button>
  )
}
