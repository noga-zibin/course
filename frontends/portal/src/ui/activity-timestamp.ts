import {copyText} from '../platform/i18n';

export function calendarDay(value: Date) {
  return Date.UTC(value.getFullYear(), value.getMonth(), value.getDate());
}

export function formatActivityTimestamp(
  stamp: number | string,
  locale: string,
  today = calendarDay(new Date()),
  callHistory = false,
) {
  const date = new Date(stamp);
  const days = (today - calendarDay(date)) / 86_400_000;
  if (days === 0) return date.toLocaleTimeString(locale, {hour: 'numeric', minute: '2-digit'});
  if (days === 1) return copyText('Yesterday');
  if (days > 1 && days <= (callHistory ? 7 : 6)) return date.toLocaleDateString(locale, {weekday: 'long'});
  if (callHistory) return date.toLocaleDateString(locale, {month: 'numeric', day: 'numeric', year: '2-digit'});
  return date.toLocaleDateString(locale, {
    month: 'short',
    day: 'numeric',
    ...(date.getFullYear() !== new Date(today).getUTCFullYear() ? {year: 'numeric' as const} : {}),
  });
}
