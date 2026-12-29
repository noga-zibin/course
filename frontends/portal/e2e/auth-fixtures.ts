import {selectDrawerItem,checkDrawer} from './helpers';
import {expect,test,type Page} from '@playwright/test';

// Verify the initial overview before any scroll. On short Safari viewports
// the language picker and the bottom of the profile cannot fit together.
export async function expectRestoredProfile(page:Page,name:string,status:RegExp){
  const profile=page.getByTestId('account-profile-card');
  const heading=profile.getByRole('heading',{name,exact:true});
  await expect(heading).toBeVisible();
  await expect(heading).toBeInViewport({ratio:1});
  await expect(profile.getByRole('button',{name:status})).toBeInViewport({ratio:1});
  await expect(page.getByTestId('portal-dialog-scroll').getByTestId('login-language')).toBeInViewport({ratio:1});
  const [card,viewport]=await Promise.all([profile.boundingBox(),page.getByTestId('portal-dialog-scroll').boundingBox()]);
  if(card && viewport && card.y+card.height>viewport.y+viewport.height){
    await test.info().attach('restored-account-overview',{body:await page.screenshot(),contentType:'image/png'});
  }
  await profile.scrollIntoViewIfNeeded();
  await expect(profile).toBeInViewport({ratio:1});
  await expect(profile.getByRole('button',{name:'Log out',exact:true})).toBeInViewport({ratio:1});
}

/** Disposable-loopback provider fixture; no Google, email or SMS service runs. */
export async function verifiedSignInFixtures(page:Page,accounts:any[]){
  await page.route('**/auth/config',route=>route.fulfill({json:{google_client_id:'fixture-google-client',email_login_enabled:true,phone_login_enabled:true}}));
  await page.addInitScript(()=>{
    if(window!==window.top)return;
    const state={token:'',callbacks:[] as ((result:any)=>void)[],current:null as null|((result:any)=>void)};
    (window as any).__testGoogle=state;
    (window as any).google={accounts:{id:{
      initialize({callback}:any){state.current=callback;state.callbacks.push(callback);},
      renderButton(holder:HTMLElement,options:{locale:string;width:number;text:string;logo_alignment:string}){
        const button=document.createElement('button');
        button.textContent='Test Google sign-in';
        button.dataset.locale=options.locale;
        button.dataset.text=options.text;
        button.dataset.logoAlignment=options.logo_alignment;
        Object.assign(button.style,{display:'block',width:options.width+'px',height:'40px'});
        button.onclick=()=>state.current?.({credential:state.token});
        holder.appendChild(button);
      },
    }}};
  });
  await page.route('**/auth/me',route=>{
    const account=accounts.find(a=>a.id===route.request().headers()['x-user-id']);
    return account?route.fulfill({json:{...account,linked_accounts:account.linked??[]}}):route.fallback();
  });
  await page.route('**/auth/google',async route=>{
    const account=accounts.find(account=>account.id===route.request().postDataJSON().id_token);
    if(!account)return route.fulfill({status:401,json:{detail:'Unknown disposable provider fixture'}});
    if(!account.linked?.some((link:any)=>link.kind==='google'))account.linked=[...account.linked??[],{kind:'google',identifier:'fixture-subject',google_email:'player@google.example'}];
    await route.fulfill({json:{...account,user_id:account.id,linked_accounts:account.linked}});
  });
}

export async function seedAccounts(page:Page,accounts:any[]){
  await page.addInitScript(accounts=>{
    if(window!==window.top||sessionStorage.getItem('auth-fixture-seeded'))return;
    localStorage.setItem('game-platform.accounts.v1',JSON.stringify(accounts));localStorage.setItem('game-platform.current-account.v1',accounts[0].id);sessionStorage.setItem('auth-fixture-seeded','yes');
  },accounts);
}

export async function signInWithGoogleFixture(page:Page,account:any){
  await page.evaluate(id=>{(window as any).__testGoogle.token=id;},account.id);
  await page.getByRole('button',{name:'Test Google sign-in',exact:true}).click();
  await checkDrawer(page,()=>expect(page.getByRole('button',{name:'Account menu',exact:true})).toHaveAccessibleDescription(account.display_name));
  await expect(page.getByRole('button',{name:'Test Google sign-in',exact:true})).toHaveCount(0);
}

export async function logoutAndSignIn(page:Page,account:any){
  const logout=page.getByRole('button',{name:'Log out',exact:true});
  if(!await logout.isVisible())await selectDrawerItem(page,'account');
  await logout.click();
  await signInWithGoogleFixture(page,account);
}
