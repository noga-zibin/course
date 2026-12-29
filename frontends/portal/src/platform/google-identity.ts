const identity: {
  isIOSBrowser(): boolean;
  unsupportedGoogleBrowser(userAgent?: string, standalone?: boolean, ios?: boolean): boolean;
  loadGoogleIdentity(feature: 'id' | 'oauth2', language?: string, retry?: boolean): Promise<void>;
} = require('../../../../static/shared/google-identity.js');
export const {isIOSBrowser, unsupportedGoogleBrowser, loadGoogleIdentity} = identity;
