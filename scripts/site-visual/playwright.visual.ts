import {defineConfig} from '@playwright/test';
import config from './playwright.config';

// Preserve both production browser projects. Exercise the additional visual
// cases at the other chat sizes without multiplying all platform tests.
const sizes=[['iphone',393,852],['ipad',820,1180],['laptop',1440,900]] as const;
// Other journeys create games concurrently. Keep both directory states
// independent of worker order while serving the real /game-index handler.
const server=config.webServer;
if(!server||Array.isArray(server))throw new Error('Website captures require the disposable browser server');
const directoryServers=['smoke','chat','components'].includes(process.env.FOCUS??'')?[]:
  ['8129','8130'].map(port=>({
    ...server,url:`http://127.0.0.1:${port}/health`,reuseExistingServer:false,
    env:{...server.env,E2E_PORT:port,E2E_DIRECTORY_FIXTURES:port==='8130'?'1':'0'},
  }));
export default defineConfig({
  ...config,
  webServer:[{...server,env:{...server.env,E2E_VISUAL_PUZZLES:'1'}},...directoryServers],
  projects:[...config.projects!,{
    name:'pdf',testMatch:/\/chat-compose\.spec\.ts$/,
    grep:/chat media opens full screen and a report screenshot retains a photo$/,
    use:{channel:'chromium',viewport:{width:1280,height:720}},
  },...sizes.map(([name,width,height])=>({
    name,
    testMatch:/\/(chat-extra|screens|components|public|compat)\.spec\.ts$/,
    use:{viewport:{width,height},isMobile:name!=='laptop',hasTouch:name!=='laptop'},
  }))],
});
