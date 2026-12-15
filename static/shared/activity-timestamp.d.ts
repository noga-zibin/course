export function calendarDay(value: Date): number;

export type ActivityTimestampOptions = {
  today?: number;
  translate?: (label: 'Today' | 'Yesterday') => string;
  style?: 'activity' | 'day-heading' | 'time' | 'deadline' | 'call-detail';
};

export function formatActivityTimestamp(
  stamp: Date | number | string | null | undefined,
  locale: string,
  options?: ActivityTimestampOptions,
): string;
