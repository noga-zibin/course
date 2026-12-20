import fs from 'node:fs';
import path from 'node:path';
import {expect,type BrowserContext,type Page} from '@playwright/test';

// Keep the account backdrop independent of games created by other test files.
const starter=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../src/core/bundled-tictactoe.json'),'utf8'));
const cover=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8')).images[0].svg;
export async function stubAccountCatalog(context:BrowserContext){
  const {id,name,version,description,allowed_player_counts,renderer_type}=starter;
  const cover_url=`/games/${id}/versions/${version}/cover`;
  const card={id,name,version,description,allowed_player_counts,renderer_type,cover_url};
  await context.route('**/v2/games/carousels',route=>route.fulfill({json:[
    {id:'new',title:'New Games',has_games:true},{id:'popular',title:'Popular Games',has_games:true},
  ]}));
  await context.route('**/v2/games/carousels/{new,popular}?*',route=>route.fulfill({json:{items:[card],next_cursor:null}}));
  await context.route('**'+cover_url,route=>route.fulfill({contentType:'image/svg+xml',body:cover}));
}

export async function waitForAccountCatalog(page:Page){
  const art=page.getByTestId('category-new').getByRole('img',{name:starter.name,exact:true});
  await art.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  await expect(art).toBeInViewport();
}
