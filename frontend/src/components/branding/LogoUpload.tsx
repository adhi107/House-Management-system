import { useEffect, useId, useRef, useState, type ChangeEvent } from 'react'
import { ImagePlus, Trash2 } from 'lucide-react'

const LOGO_TYPES = ['image/png', 'image/jpeg', 'image/webp']

export function LogoUpload({ label, value, onChange, onPendingChange }: {
  label: string
  value: string | null
  onChange: (image: string | null) => void
  onPendingChange?: (pending: boolean) => void
}) {
  const id = useId()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const selection = useRef(0)

  useEffect(() => () => { selection.current += 1 }, [])

  function setReading(reading: boolean) {
    setPending(reading)
    onPendingChange?.(reading)
  }

  function loadFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    const current = ++selection.current
    setError('')
    if (!LOGO_TYPES.includes(file.type) || file.size > 256 * 1024) {
      setReading(false)
      setError('Choose a PNG, JPEG, or WebP image up to 256 KB.')
      return
    }

    setReading(true)
    const finish = (message: string, imageUrl?: string) => {
      if (current !== selection.current) return
      setReading(false)
      setError(message)
      if (imageUrl) onChange(imageUrl)
    }
    const failed = () => finish('The logo image could not be read.')

    const reader = new FileReader()
    reader.onload = () => {
      if (current !== selection.current) return
      const imageUrl = String(reader.result)
      const image = new Image()
      image.onload = () => {
        if (Math.max(image.naturalWidth, image.naturalHeight) > 1200) {
          finish('Choose an image no larger than 1200 × 1200 pixels.')
        } else {
          finish('', imageUrl)
        }
      }
      image.onerror = failed
      image.src = imageUrl
    }
    reader.onerror = failed
    reader.readAsDataURL(file)
  }

  return (
    <div className="account-field logo-upload">
      <label htmlFor={id} className="input-label">{label}</label>
      <div className="logo-upload-row">
        <span className="portal-brand-logo" aria-hidden="true">
          {value ? <img src={value} alt="" /> : <ImagePlus size={21} />}
        </span>
        <input id={id} type="file" className="input logo-upload-file" accept={LOGO_TYPES.join(',')} onChange={loadFile} aria-describedby={id + '-hint'} />
        {value && (
          <button type="button" className="btn btn-secondary btn-icon" title="Remove logo" aria-label="Remove logo" onClick={() => { selection.current += 1; setReading(false); setError(''); onChange(null) }}>
            <Trash2 size={17} aria-hidden="true" />
          </button>
        )}
      </div>
      <small className={error ? 'text-danger' : 'text-muted'} id={id + '-hint'} aria-live="polite">{pending ? 'Reading logo…' : error || 'PNG, JPEG, or WebP, up to 256 KB.'}</small>
    </div>
  )
}
