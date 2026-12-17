import React from 'react'

export const RENT_REMINDER_OPTIONS = [
  { key: 'upcoming', label: 'Upcoming reminder', timing: 'days before due date', days: 3 },
  { key: 'due_today', label: 'Due today reminder', timing: 'On the due date' },
  { key: 'overdue', label: 'Overdue reminder', timing: 'days after due date', days: 2 },
  { key: 'follow_up', label: 'Payment follow-up', timing: 'days after due date', days: 5 },
] as const

export type RentReminderKey = typeof RENT_REMINDER_OPTIONS[number]['key']

export type RentReminderRule = {
  enabled: boolean
  delivery_time: string
  days: string
}

export type RentReminderSettings = {
  delivery_time: string
  payment_confirmation: boolean
  rules: Record<RentReminderKey, RentReminderRule>
}

export function readRentReminderSettings(saved?: Record<string, any> | null): RentReminderSettings {
  return {
    delivery_time: saved?.delivery_time ?? '09:00',
    payment_confirmation: saved?.payment_confirmation ?? true,
    rules: Object.fromEntries(
      RENT_REMINDER_OPTIONS.map(option => {
        const rule = saved?.[option.key]
        return [
          option.key,
          {
            enabled: rule?.enabled ?? true,
            delivery_time: rule?.delivery_time ?? '',
            days: 'days' in option ? String(rule?.days ?? option.days) : '',
          },
        ]
      })
    ) as RentReminderSettings['rules'],
  }
}

export function toRentNotificationsPayload(value: RentReminderSettings) {
  return {
    delivery_time: value.delivery_time || '09:00',
    payment_confirmation: value.payment_confirmation,
    upcoming: {
      enabled: value.rules.upcoming.enabled,
      days: Number(value.rules.upcoming.days) || 3,
      delivery_time: value.rules.upcoming.delivery_time || null,
    },
    due_today: {
      enabled: value.rules.due_today.enabled,
      delivery_time: value.rules.due_today.delivery_time || null,
    },
    overdue: {
      enabled: value.rules.overdue.enabled,
      days: Number(value.rules.overdue.days) || 2,
      delivery_time: value.rules.overdue.delivery_time || null,
    },
    follow_up: {
      enabled: value.rules.follow_up.enabled,
      days: Number(value.rules.follow_up.days) || 5,
      delivery_time: value.rules.follow_up.delivery_time || null,
    },
  }
}

export function RentNotificationFields({
  value,
  onChange,
  idPrefix = 'whatsapp',
}: {
  value: RentReminderSettings
  onChange: React.Dispatch<React.SetStateAction<RentReminderSettings>>
  idPrefix?: string
}) {
  const patchRule = (key: RentReminderKey, patch: Partial<RentReminderRule>) =>
    onChange(current => ({
      ...current,
      rules: { ...current.rules, [key]: { ...current.rules[key], ...patch } },
    }))

  return (
    <fieldset
      style={{
        minWidth: 0,
        border: '1px solid rgb(var(--border))',
        borderRadius: '0.625rem',
        padding: '0.75rem',
      }}
    >
      <legend className="input-label">Notification scheduling preferences</legend>
      <p className="text-muted" style={{ fontSize: '0.75rem', margin: '0 0 0.75rem' }}>
        Applies across enabled properties. All reminder times are IST.
      </p>
      <div className="form-group">
        <label className="input-label" htmlFor={`${idPrefix}-default-time`}>
          Default reminder time
        </label>
        <input
          id={`${idPrefix}-default-time`}
          className="input"
          type="time"
          required
          value={value.delivery_time}
          onChange={event =>
            onChange(current => ({ ...current, delivery_time: event.target.value }))
          }
        />
      </div>
      {RENT_REMINDER_OPTIONS.map(option => {
        const rule = value.rules[option.key]
        return (
          <div className="form-group" key={option.key}>
            <label className="input-label flex items-center gap-2">
              <input
                type="checkbox"
                checked={rule.enabled}
                onChange={event => patchRule(option.key, { enabled: event.target.checked })}
              />
              {option.label}
            </label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
              {'days' in option ? (
                <label className="text-muted" style={{ flex: '1 1 8rem', fontSize: '0.75rem' }}>
                  {option.timing}
                  <input
                    className="input"
                    type="number"
                    min={1}
                    max={365}
                    step={1}
                    required
                    value={rule.days}
                    onChange={event => patchRule(option.key, { days: event.target.value })}
                  />
                </label>
              ) : (
                <span className="text-muted" style={{ flex: '1 1 8rem', fontSize: '0.75rem' }}>
                  {option.timing}
                </span>
              )}
              <label className="text-muted" style={{ flex: '1 1 8rem', fontSize: '0.75rem' }}>
                Time override (optional)
                <input
                  className="input"
                  type="time"
                  value={rule.delivery_time}
                  onChange={event => patchRule(option.key, { delivery_time: event.target.value })}
                />
              </label>
            </div>
          </div>
        )
      })}
      <label className="input-label flex items-center gap-2">
        <input
          type="checkbox"
          checked={value.payment_confirmation}
          onChange={event =>
            onChange(current => ({ ...current, payment_confirmation: event.target.checked }))
          }
        />
        Payment confirmation
      </label>
      <small className="text-muted">Queued immediately after a recorded or verified payment.</small>
    </fieldset>
  )
}
