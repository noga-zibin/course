import {test} from 'node:test';
import assert from 'node:assert/strict';
import {phoneLoginCountries} from '../src/core/phone-login';

test('the country picker supports name searches without Intl.DisplayNames', () => {
  const descriptor = Object.getOwnPropertyDescriptor(Intl, 'DisplayNames')!;
  try {
    Object.defineProperty(Intl, 'DisplayNames', {value: undefined, configurable: true});
    for (const [locale, name] of Object.entries({
      'en-US': 'Canada', es: 'Canadá', fr: 'Canada', de: 'Kanada',
      'pt-BR': 'Canadá', zh: '加拿大', hi: 'कनाडा', ar: 'كندا',
    })) {
      const countries = phoneLoginCountries(locale);
      assert.equal(countries.find(row => row.country === 'CA')?.label, name+' (+1)');
      for (const row of countries) assert.notEqual(row.name, row.country, locale+' '+row.country);
    }
  } finally {
    Object.defineProperty(Intl, 'DisplayNames', descriptor);
  }
});
