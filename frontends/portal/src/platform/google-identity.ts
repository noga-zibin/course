const identity: {
  isIOSBrowser(): boolean;
  embeddedIOSBrowser(userAgent: string, standalone: boolean): boolean;
  loadGoogleIdentity(feature: 'id' | 'oauth2', language?: string): Promise<void>;
} = require('../../../../static/shared/google-identity.js');
export const {isIOSBrowser, embeddedIOSBrowser, loadGoogleIdentity} = identity;
