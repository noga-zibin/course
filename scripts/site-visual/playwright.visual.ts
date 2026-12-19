import {defineConfig} from '@playwright/test';
import config from './playwright.config';

// Preserve both production browser projects. Exercise the additional visual
// cases at the other chat sizes without multiplying all platform tests.
const sizes=[['iphone',393,852],['ipad',820,1180],['laptop',1440,900]] as const;
export default defineConfig({
  ...config,
  projects:[...config.projects!,...sizes.map(([name,width,height])=>({
    name,
    testMatch:/\/(chat-extra|screens|components|public|compat)\.spec\.ts$/,
    use:{viewport:{width,height},isMobile:name!=='laptop',hasTouch:name!=='laptop'},
  }))],
});
