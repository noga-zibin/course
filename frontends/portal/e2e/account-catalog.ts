import {stubDailyChallenge} from './daily-challenge';
import fs from 'node:fs';
import path from 'node:path';
import {expect,type BrowserContext,type Page} from '@playwright/test';

// Keep the account backdrop independent of games created by other test files.
const starter=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../src/core/bundled-tictactoe.json'),'utf8'));
const cover=JSON.parse(fs.readFileSync(path.resolve(__dirname,'../../../games/declarative/tictactoe.json'),'utf8')).images[0].svg;
type CatalogFixture = {id:string;name:string};
export async function stubAccountCatalog(context:BrowserContext,extra?:CatalogFixture){
  await stubDailyChallenge(context,'not_played');
  await stubCatalogRows(context,extra);
}

export async function stubCatalogRows(context:BrowserContext,extra?:CatalogFixture){
  const {id,name,version,description,allowed_player_counts,renderer_type}=starter;
  const cover_url=`/games/${id}/versions/${version}/cover`;
  const card={id,name,version,description,allowed_player_counts,renderer_type,cover_url};
  const items=extra?[card,{...card,...extra}]:[card];
  await context.route('**/v2/games/carousels',route=>route.fulfill({json:[
    {id:'new',title:'New Games',has_games:true},{id:'popular',title:'Popular Games',has_games:true},
  ]}));
  await context.route('**/v2/games/carousels/{new,popular}?*',route=>route.fulfill({json:{items,next_cursor:null}}));
  await context.route('**'+cover_url,route=>route.fulfill({contentType:'image/svg+xml',body:cover}));
}

export async function waitForAccountCatalog(page:Page){
  const art=page.getByTestId('category-new').getByRole('img',{name:starter.name,exact:true});
  await art.locator('xpath=self::img | .//img').first().evaluate((image:HTMLImageElement)=>image.decode());
  const challenge=page.getByTestId('daily-seed-card');
  if(await challenge.count()){
    await challenge.locator('img').first().evaluate((image:HTMLImageElement)=>image.decode());
    // The signed-in challenge can push the cover below a short viewport.
    // Inspect it there, then restore the overview for the next interaction.
    const below=await art.evaluate(node=>node.getBoundingClientRect().top>=innerHeight);
    if(below)await art.scrollIntoViewIfNeeded();
    await expect(art).toBeInViewport();
    if(below)await page.getByTestId('page-title').scrollIntoViewIfNeeded();
  }else{
    await expect(art).toBeInViewport();
  }
}

export async function expectPickerPictures(page:Page){
  const choices=page.getByTestId('avatar-picker').getByRole('button');
  await expect(choices.first()).toBeVisible();
  // The grid reserves its full height before all the images have started.
  // Checking just the currently mounted images misses failed or queued slots.
  await Promise.all((await choices.all()).map(async choice=>{
    await expect(choice).toBeEnabled();
    await expect(choice).not.toHaveAccessibleName('Retry');
    await choice.locator('img').evaluate((image:HTMLImageElement)=>image.decode());
  }));
}
