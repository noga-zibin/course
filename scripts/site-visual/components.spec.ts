import {test,expect} from '@playwright/test';
for(const [state,text] of Object.entries({
  guest:'Log in to see your streak',loading:'Loading…',error:'Daily progress unavailable',
  offline:'Offline',ready:'Daily grant ready',claimed:'is not available right now',
  boundary:'Reload the screen',graphics:'remaining',
})){
  test('component states · '+state,async({page,baseURL})=>{
    if(!baseURL||new URL(baseURL).hostname!=='127.0.0.1')throw Error('Requires disposable server');
    await page.goto('/portal?visual-case='+state);
    await expect(page.getByTestId('visual-case')).toContainText(text);
    if(state==='ready')await expect(page.getByText('ABC123YZ')).toBeVisible();
    if(state==='graphics')await expect(page.locator('svg').first()).toBeVisible();
  });
}
