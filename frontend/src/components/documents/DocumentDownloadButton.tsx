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

interface DocumentDownloadButtonProps {
  id: string
  name: string
  filename?: string
  className?: string
  label?: string
}

export function DocumentDownloadButton({
  id,
  name,
  filename,
  className = 'btn btn-secondary btn-sm',
  label = 'Download',
}: DocumentDownloadButtonProps) {
  const [downloading, setDownloading] = useState(false)
  const { error } = useToast()

  async function download() {
    setDownloading(true)
    try {
      const { data } = await documentApi.download(id)
      const extension = filename?.match(/\.[a-z0-9]{1,8}$/i)?.[0] || FILE_EXTENSIONS[data.type] || ''
      const fileName = name.trim() || filename || 'Document'
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = !extension || fileName.toLowerCase().endsWith(extension.toLowerCase()) ? fileName : fileName + extension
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
      className={className}
      onClick={download}
      disabled={downloading}
      aria-label={label + ' ' + name}
    >
      <Download size={15} aria-hidden="true" />
      {downloading ? 'Downloading…' : label}
    </button>
  )
}
