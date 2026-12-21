import { requireOptionalNativeModule } from 'expo-modules-core';
interface LegacyPortalModule {
  readLocalUiTest(): boolean;
}

export function readLocalUiTest(): boolean {
  return requireOptionalNativeModule<LegacyPortalModule>('LegacyPortal')?.readLocalUiTest() === true;
}
