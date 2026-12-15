import {getCountries, getCountryCallingCode, parsePhoneNumberFromString, type CountryCode} from 'libphonenumber-js/min';

export type {CountryCode};

export function phoneLoginCallingCode(country: CountryCode) {
  return `+${getCountryCallingCode(country)}`;
}

export function phoneLoginCountries(locale: string) {
  const names = typeof Intl.DisplayNames === 'function'
    ? new Intl.DisplayNames([locale], {type: 'region'}) : null;
  return getCountries().map(country => {
    const name = names?.of(country) || country;
    return {country, name, label: `${name} (${phoneLoginCallingCode(country)})`};
  }).sort((left, right) => left.name.localeCompare(right.name, locale));
}

export function phoneLoginNumber(value: string, country?: CountryCode) {
  const number = value.replace(/[\s().-]/g, '');
  if (/^\+[0-9]{7,15}$/.test(number)) return number;
  if (!country || !/^[0-9]+$/.test(number)) return undefined;
  const parsed = parsePhoneNumberFromString(number, {defaultCountry: country, extract: false});
  // An international dialing prefix can otherwise make a local-looking input target another country.
  if (parsed?.countryCallingCode === getCountryCallingCode(country) && parsed.isPossible()) return parsed.number;
}
