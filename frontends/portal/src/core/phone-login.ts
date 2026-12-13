import {getCountryCallingCode, isSupportedCountry, parsePhoneNumberFromString, type CountryCode} from 'libphonenumber-js/min';

export function phoneLoginRegion(locale = Intl.DateTimeFormat().resolvedOptions().locale) {
  const country = typeof Intl.Locale === 'function'
    ? new Intl.Locale(locale).maximize().region
    : locale.split('-').slice(1).find(part => /^[A-Z]{2}$/.test(part));
  if (!country || !isSupportedCountry(country)) return undefined;
  return {country: country as CountryCode, callingCode: `+${getCountryCallingCode(country as CountryCode)}`};
}

export function phoneLoginNumber(value: string, country = phoneLoginRegion()?.country) {
  const number = value.replace(/[\s().-]/g, '');
  if (/^\+[0-9]{7,15}$/.test(number)) return number;
  if (!country || !/^[0-9]+$/.test(number)) return undefined;
  const parsed = parsePhoneNumberFromString(number, {defaultCountry: country, extract: false});
  // An international dialing prefix can otherwise make a local-looking input target another country.
  if (parsed?.countryCallingCode === getCountryCallingCode(country) && parsed.isPossible()) return parsed.number;
}
