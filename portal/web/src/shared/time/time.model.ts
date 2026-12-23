import type { Moment } from './time.types.ts'

/** The gateway gives times in seconds since 1970. */
export function moment(seconds: number): Moment {
  const date = new Date(seconds * 1000)
  const format = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  return { iso: date.toISOString(), text: format.format(date) }
}

/** The day it is for the reader, as a date field writes it. */
export function dayOf(seconds: number): string {
  const date = new Date(seconds * 1000)
  const parts = [date.getFullYear(), date.getMonth() + 1, date.getDate()]
  return parts.map((part) => String(part).padStart(2, '0')).join('-')
}

/** When a day from a date field is over, for the reader. */
export function endOf(day: string): number {
  const date = new Date(`${day}T00:00:00`)
  date.setDate(date.getDate() + 1)
  return date.getTime() / 1000
}
