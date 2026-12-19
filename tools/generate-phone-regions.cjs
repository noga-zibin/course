// Use Node's ICU data to supply region names to JavaScript runtimes without
// Intl.DisplayNames. Regenerate when adding a locale or updating phone metadata.
const {readFileSync, writeFileSync} = require('node:fs');
const {join} = require('node:path');

const metadata = JSON.parse(readFileSync(join(__dirname, '../frontends/portal/node_modules/libphonenumber-js/metadata.min.json'), 'utf8'));
const regions = Object.keys(metadata.countries).sort();
const data = {};
for (const locale of ['en', 'es', 'fr', 'de', 'pt', 'zh', 'hi', 'ar']) {
  const names = new Intl.DisplayNames(locale, {type: 'region'});
  data[locale] = Object.fromEntries(regions.map(code => [code, names.of(code)]));
}
writeFileSync(join(__dirname, '../frontends/portal/src/core/phone-regions.json'), JSON.stringify(data, null, 2)+'\n');
