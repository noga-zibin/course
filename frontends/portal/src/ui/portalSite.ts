// This module is the one asynchronous web entry. Keep the full offline
// dictionaries alongside the screens that use them.
import {installFullDictionary} from '../platform/offlineText.web';
import {offlineText} from '../platform/fullDictionary';
installFullDictionary(offlineText);
export {destinations} from './site';
