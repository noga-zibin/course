import {defineConfig} from '@playwright/test';
import config from './playwright.config';

// Preserve both production browser projects. Exercise the additional visual
// cases at the other chat sizes without multiplying all platform tests.
const sizes=[['iphone',393,852],['ipad',820,1180],['laptop',1440,900]] as const;
// Other journeys create games concurrently. Serve the empty directory,
// ranked directory and public game imports from independent catalogs.
const server=config.webServer;
if(!server||Array.isArray(server))throw new Error('Website captures require the disposable browser server');
const directoryServers=['smoke','chat','components'].includes(process.env.FOCUS??'')?[]:
  [['8129','0'],['8130','1'],['8131','related']].map(([port,fixture])=>({
    ...server,url:`http://127.0.0.1:${port}/health`,reuseExistingServer:false,
    env:{...server.env,E2E_PORT:port,E2E_DIRECTORY_FIXTURES:fixture,
      E2E_VISUAL_PUZZLES:fixture==='related'?'1':'0'},
  }));
export default defineConfig({
  ...config,
  metadata:{...config.metadata,relatedGameFixtures:true,visualPuzzles:true,visualClubs:true},
  webServer:[{...server,env:{...server.env,E2E_VISUAL_PUZZLES:'1',E2E_VISUAL_CLUBS:'1'}},...directoryServers],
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
