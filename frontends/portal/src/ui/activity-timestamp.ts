import {copyText} from '../platform/i18n';
import {formatActivityTimestamp as formatTimestamp,type ActivityTimestampOptions} from '../../../../static/shared/activity-timestamp';
export {calendarDay} from '../../../../static/shared/activity-timestamp';

export function formatActivityTimestamp(
  stamp: Date | number | string | null | undefined,
  locale: string,
  options?: Omit<ActivityTimestampOptions, 'translate'>,
) {
  return formatTimestamp(stamp, locale, {...options, translate: copyText});
}
