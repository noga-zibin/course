import {stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {selectDrawerItem,createUser,createUserWithFixedAvatar,loginAs} from './helpers';
import {verifiedSignInFixtures,logoutAndSignIn} from './auth-fixtures';
import {test,expect,type APIRequestContext,type Locator,type Page} from '@playwright/test';
import copy from '../src/platform/ui-copy.json';

test.use({timezoneId:'UTC'});

test.beforeEach(async({baseURL,context})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Deletion checks require a disposable loopback server.');
  await stubAccountCatalog(context);
});
const headers=(user:any)=>({'X-User-Id':user.id,'X-User-Password':user.password});
async function profile(request:APIRequestContext,user:any){const response=await request.get(`/users/${user.id}`,{headers:headers(user)});expect(response.ok()).toBeTruthy();return response.json();}
async function openAccount(page:Page){await selectDrawerItem(page,'account');return page.getByRole('dialog');}
async function centerPanel(panel:Locator){
  await panel.evaluate(element=>element.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
  await expect(panel).toBeInViewport({ratio:1});
}
// Centering the warning alone can scroll the affected account out of view.
async function showAccountAction(dialog:Locator,name:string,action:Locator){
  await action.waitFor();
  await dialog.getByTestId('account-profile-card').evaluate(card=>card.scrollIntoView({block:'center',inline:'nearest',behavior:'instant'}));
  // The offline notice can extend the panel just past the bottom of the dialog.
  await action.evaluate(panel=>panel.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'}));
  await expect(dialog.getByRole('heading',{name,exact:true})).toBeInViewport({ratio:1});
  await expect(action).toBeInViewport({ratio:1});
}
async function showConfirmation(dialog:Locator,name:string){
  const panel=dialog.getByTestId('account-deletion-confirmation');
  await dialog.getByRole('button',{name:'Request account deletion',exact:true}).click()
    .then(()=>showAccountAction(dialog,name,panel));
  await expect(panel.getByRole('button',{name:'Confirm account deletion',exact:true})).toBeInViewport({ratio:1});
  await expect(panel.getByRole('button',{name:'Keep my account',exact:true})).toBeInViewport({ratio:1});
}
const deletionResponse=(page:Page,method:string)=>page.waitForResponse(response=>response.request().method()===method&&new URL(response.url()).pathname==='/users/me/deletion-request');

test('public deletion instructions explain login, profile, confirmation and the undo window',async({page})=>{
  await page.goto('/delete-account');
  await expect(page.getByRole('heading',{name:'Delete your BuildPlay account',exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Open BuildPlay',exact:true})).toHaveAttribute('href','/portal');
  await expect(page.locator('ol')).toContainText('log in to the account you want to delete');
  await expect(page.locator('ol')).toContainText('your profile picture in the top bar');
  await expect(page.locator('ol')).toContainText('“Account menu”');
  await expect(page.locator('body')).toContainText('You have 24 hours to undo your request.');
  await expect(page.locator('ol')).toContainText('Confirm account deletion');
  await expect(page.getByRole('heading',{name:'How to undo a request',exact:true})).toBeVisible();
  await expect(page.locator('body')).toContainText('permanent deletion may take up to another hour');
  await expect(page.locator('body')).not.toContainText('Send an email');
});

test('confirmation dismissals do not mutate and a confirmed request survives reload until undo',async({page,request,context})=>{
  const user=await createUserWithFixedAvatar(request,'Jordan Lee');
  await loginAs(page,user);await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const mutations:string[]=[];page.on('request',r=>{if(new URL(r.url()).pathname==='/users/me/deletion-request')mutations.push(r.method());});
  let dialog=await openAccount(page);
  await showConfirmation(dialog,user.display_name);
  await expect(dialog.getByRole('heading',{name:'Delete this account?',exact:true})).toBeVisible();
  await page.screenshot({path:test.info().outputPath('deletion-confirmation.png')});
  // Losing connectivity after opening confirmation must not leave the
  // destructive action enabled, or prevent the user from backing out.
  const confirm=dialog.getByRole('button',{name:'Confirm account deletion',exact:true});
  const keep=dialog.getByRole('button',{name:'Keep my account',exact:true});
  await context.setOffline(true);
  try{
    await expect(confirm).toBeDisabled()
      .then(()=>showAccountAction(dialog,user.display_name,dialog.getByTestId('account-deletion-confirmation')));
    await expect(dialog.getByText('Connect to the internet to update account deletion.',{exact:true})).toBeInViewport({ratio:1});
    await expect(keep).toBeEnabled();
    await page.screenshot({path:test.info().outputPath('deletion-confirmation-offline.png')});
    await keep.click();
    await expect(confirm).toHaveCount(0);
  }finally{await context.setOffline(false);}
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeEnabled({timeout:15000});
  expect(mutations).toEqual([]);expect((await profile(request,user)).deletion_scheduled_at).toBeNull();
  await showConfirmation(dialog,user.display_name);
  await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  expect(mutations).toEqual([]);
  dialog=await openAccount(page);
  await expect(dialog.getByTestId('account-deletion-confirmation')).toHaveCount(0);
  await showAccountAction(dialog,user.display_name,dialog.getByRole('button',{name:'Request account deletion',exact:true}));
  await context.setOffline(true);
  try{
    const requestDeletion=dialog.getByRole('button',{name:'Request account deletion',exact:true});
    await expect(requestDeletion).toBeDisabled();
    await expect(requestDeletion).toBeInViewport({ratio:1});
    await page.screenshot({path:test.info().outputPath('deletion-request-offline.png')});
  }finally{await context.setOffline(false);}
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeEnabled({timeout:15000});
  await showConfirmation(dialog,user.display_name);
  const scheduled=deletionResponse(page,'POST');
  await dialog.getByRole('button',{name:'Confirm account deletion',exact:true}).click()
    .then(()=>showAccountAction(dialog,user.display_name,dialog.getByTestId('account-deletion-status')));
  const response=await scheduled;expect(response.status()).toBe(200);const accepted=await response.json();
  await expect(dialog.getByTestId('account-deletion-status')).toContainText('Account deletion scheduled');
  const deadline=await page.evaluate(value=>{
    const date=new Date(value);
    return date.toLocaleDateString('en',{month:'short',day:'numeric',year:date.getFullYear()===new Date().getFullYear()?undefined:'numeric'});
  },accepted.deletion_scheduled_at);
  const deadlineLabel=`Undo before ${deadline}.`;
  await expect(dialog.getByTestId('account-deletion-status').getByText(deadlineLabel,{exact:true})).toBeVisible();
  await dialog.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByTestId('account-deletion-warning')).toBeVisible();
  await page.screenshot({path:test.info().outputPath('deletion-scheduled.png')});
  await page.reload().then(()=>waitForAccountCatalog(page));
  await expect(page.getByTestId('account-deletion-warning').getByText(deadlineLabel,{exact:true})).toBeVisible({timeout:15000});
  await page.screenshot({path:test.info().outputPath('deletion-after-reload.png')});
  expect((await profile(request,user)).deletion_scheduled_at).toBe(accepted.deletion_scheduled_at);
  const undone=deletionResponse(page,'DELETE');
  await page.getByTestId('account-deletion-warning').getByRole('button',{name:'Undo account deletion',exact:true}).click();
  expect((await undone).status()).toBe(200);
  await expect(page.getByTestId('account-deletion-warning')).toHaveCount(0);
  expect((await profile(request,user)).deletion_scheduled_at).toBeNull();
  dialog=await openAccount(page);
  await expect(dialog.getByTestId('account-deletion-status')).toHaveCount(0);
  await centerPanel(dialog.getByRole('heading',{name:user.display_name,exact:true}));
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeInViewport({ratio:1});
  expect(mutations).toEqual(['POST','DELETE']);
});

test('a saved request and its confirmation remain isolated to the selected account',async({page,request},info)=>{
  const alice=await createUser(request,'Alice Morgan'),bob=await createUser(request,'Bob Taylor');
  await verifiedSignInFixtures(page,[alice,bob]);
  await page.addInitScript(({alice,bob})=>{localStorage.setItem('game-platform.accounts.v1',JSON.stringify([alice,bob]));localStorage.setItem('game-platform.current-account.v1',alice.id);},{alice,bob});
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));let dialog=await openAccount(page);
  await showConfirmation(dialog,alice.display_name);
  const accepted=deletionResponse(page,'POST');await dialog.getByRole('button',{name:'Confirm account deletion',exact:true}).click()
    .then(()=>showAccountAction(dialog,alice.display_name,dialog.getByTestId('account-deletion-status')));expect((await accepted).status()).toBe(200);
  await logoutAndSignIn(page,bob);
  await expect(dialog).toHaveCount(0).then(()=>waitForAccountCatalog(page));dialog=await openAccount(page);
  await expect(dialog.getByRole('heading',{name:bob.display_name,exact:true})).toBeVisible();
  await expect(dialog.getByTestId('account-deletion-status')).toHaveCount(0);
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('second-account-overview.png')});
  await showConfirmation(dialog,bob.display_name);
  await expect(dialog.getByTestId('account-deletion-confirmation')).toBeVisible();
  await page.screenshot({path:info.outputPath('second-account-confirmation.png')});
  await logoutAndSignIn(page,alice);
  await expect(dialog).toHaveCount(0).then(()=>waitForAccountCatalog(page));dialog=await openAccount(page);
  const aliceName=dialog.getByRole('heading',{name:alice.display_name,exact:true});
  // Before scrolling to Undo, the two accounts' overviews can look alike
  // at gallery scale even though only Alice has a pending request.
  await expect(aliceName).toBeInViewport({ratio:1});
  await expect(dialog.getByTestId('account-deletion-status').getByText('Account deletion scheduled',{exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('returning-account-overview.png')});
  await centerPanel(aliceName);
  await showAccountAction(dialog,alice.display_name,dialog.getByTestId('account-deletion-status'));
  await expect(dialog.getByTestId('account-deletion-status')).toBeVisible();
  await expect(dialog.getByTestId('account-deletion-confirmation')).toHaveCount(0);
  await expect(dialog.getByRole('button',{name:'Undo account deletion',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('returning-account-request.png')});
  expect((await profile(request,bob)).deletion_scheduled_at).toBeNull();
  const undone=deletionResponse(page,'DELETE');await dialog.getByRole('button',{name:'Undo account deletion',exact:true}).click();expect((await undone).status()).toBe(200);
  await expect(dialog.getByTestId('account-deletion-status')).toHaveCount(0);
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeEnabled();
  await expect(aliceName).toBeInViewport({ratio:1});
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('deletion-undone-before-scroll.png')});
  await showAccountAction(dialog,alice.display_name,dialog.getByRole('button',{name:'Request account deletion',exact:true}));
  await page.screenshot({path:info.outputPath('deletion-undone.png')});
  await centerPanel(aliceName);
  await expect(dialog.getByRole('button',{name:'Request account deletion',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('restored-account-identity.png')});
  expect((await profile(request,alice)).deletion_scheduled_at).toBeNull();
});

test('the translated profile confirmation can be dismissed without a deletion request',async({page,request},info)=>{
  const user=await createUserWithFixedAvatar(request,'نور أحمد');await loginAs(page,user);await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  const dialog=await openAccount(page);
  const language=dialog.getByTestId('login-language');
  // The translated controls are usable while the profile save is in flight.
  let savingLocale=false;
  let releaseSave!:()=>void;
  const savePending=new Promise<void>(resolve=>{releaseSave=resolve;});
  await page.route(`**/users/${user.id}`,async route=>{
    if(route.request().method()==='PATCH'&&route.request().postDataJSON().locale==='ar'){
      savingLocale=true;
      await savePending;
    }
    await route.continue();
  });
  const confirmation=dialog.getByTestId('account-deletion-confirmation');
  const requestDeletion=dialog.getByRole('button',{name:copy['Request account deletion'].ar,exact:true});
  try{
    await language.click();
    await dialog.getByRole('button',{name:/Arabic · العربية$/}).click();
    await expect(page.locator('html')).toHaveAttribute('dir','rtl');
    await expect.poll(()=>savingLocale).toBe(true);
    await expect(language).toHaveAttribute('aria-expanded','false');
    await expect(language).toHaveAttribute('aria-busy','true');
    await requestDeletion.click();
    await expect(confirmation).toBeVisible();
  }finally{releaseSave();}
  await expect(language).toBeEnabled();
  await showAccountAction(dialog,user.display_name,confirmation);
  await expect(confirmation).toBeInViewport({ratio:1});
  await expect(confirmation.getByRole('button',{name:copy['Confirm account deletion'].ar,exact:true})).toBeInViewport({ratio:1});
  const keepAccount=confirmation.getByRole('button',{name:copy['Keep my account'].ar,exact:true});
  await expect(keepAccount).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('arabic-deletion-confirmation.png')});
  await keepAccount.click();
  await expect(confirmation).toHaveCount(0);
  await centerPanel(requestDeletion);
  await page.screenshot({path:info.outputPath('arabic-account-kept.png')});
  const switches=dialog.getByRole('switch');
  await expect(switches).toHaveCount(2);
  for(const [index,control] of (await switches.all()).entries()){
    await centerPanel(control);
    await expect(control).toBeInViewport({ratio:1});
    // The native checkbox covers the complete switch. Its painted track
    // and thumb must stay inside that horizontal hit area in RTL as well.
    await expect.poll(()=>control.evaluate(input=>{
      const bounds=input.getBoundingClientRect();
      const parts=Array.from(input.parentElement!.children).filter(child=>child!==input);
      return parts.length>=2&&parts.every(part=>{
        const rect=part.getBoundingClientRect();
        return rect.width>0&&rect.left>=bounds.left-1&&rect.right<=bounds.right+1;
      });
    })).toBe(true);
    // Preserve both scroll positions even when the account views look similar.
    await page.screenshot({path:info.outputPath(`arabic-account-switch-${index+1}.png`)});
  }
  expect((await profile(request,user)).deletion_scheduled_at).toBeNull();
});
