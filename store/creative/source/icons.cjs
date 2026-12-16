const { sharp, fs } = require('./helpers.cjs');
const path = require('node:path');
const store = path.resolve(__dirname, '../..');
const input = path.resolve(store, '../frontends/portal/assets/icon.png');
fs.copyFileSync(input, path.join(store, 'apple/icon-reference.png'));
sharp(input).resize(512, 512).ensureAlpha().png().toFile(path.join(store, 'google-play/icon.png'));
