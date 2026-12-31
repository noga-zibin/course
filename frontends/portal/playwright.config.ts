import { defineConfig, devices } from '@playwright/test';
import { existsSync } from 'node:fs';
import path from 'node:path';

const root=path.resolve(__dirname,'../..');
const localPython=path.join(root,'.venv/bin/python');
const python=process.env.E2E_PYTHON||(existsSync(localPython)?localPython:'python3');
const platformCI=process.env.PORTAL_PLATFORM_CI==='1';
const webkitBoardCI=process.env.PORTAL_WEBKIT_BOARD_CI==='1';
// A fresh import UUID can yield no provable daily puzzle. Use the gallery's
// deterministic simulation and Chromium preview renderer on the disposable CI server.
const fixedPuzzles=platformCI&&!process.env.PORTAL_E2E_URL;

export default defineConfig({
  testDir:path.join(__dirname,'e2e'),
  metadata:{fixedPuzzles},
  // These suites use the separate tournament server and its fixture routes.
  testIgnore:['**/tournament.spec.ts','**/tournament-review.spec.ts'],
  fullyParallel:true, timeout:45000, retries:process.env.CI?1:0,
  grepInvert:platformCI?/@game-specific/:undefined,
  reporter:process.env.CI?[['github'],['html',{outputFolder:path.join(root,'playwright-report',webkitBoardCI?'webkit':''),open:'never'}]]:'list',
  // Page-level mocks cannot route requests owned by a service worker.
  use:{serviceWorkers:'block',baseURL:process.env.PORTAL_E2E_URL||'http://127.0.0.1:8128',trace:'retain-on-failure'},
  projects:[
    {name:'chromium',use:{...devices['Desktop Chrome']}},
    {name:'mobile',use:{...devices['Pixel 7']}},
    ...(webkitBoardCI?[{name:'webkit',use:{...devices['iPhone 13']},
      testMatch:['analytics.spec.ts','match-navigation.spec.ts','account-auth.spec.ts','catalog-search.spec.ts','chat-compose.spec.ts'],
      grep:/iOS webview|iPhone Google sign-in returns|analytics date ranges|analytics series selection|trusted drawer keeps Analytics visible|match display fits a fixed board|profile storage cleanup|saved Google login survives quota pressure|login initially focuses the heading|phone-width Account menu shows native language names|Favorites covers render while startup reads recover|catalog shows categories before personal rows|catalog keeps the first popular card in place|phone chat keeps Send in view/}]:[]),
  ],
  webServer:process.env.PORTAL_E2E_URL?undefined:{
    command:`"${python}" "${path.join(root,'e2e/start-server.py')}"`,
    url:'http://127.0.0.1:8128/health',reuseExistingServer:!process.env.CI,
    env:{E2E_PORT:'8128',...(fixedPuzzles?{E2E_VISUAL_PUZZLES:'1'}:{})},
  },
});
