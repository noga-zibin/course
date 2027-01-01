import {expectPickerPictures,stubAccountCatalog,waitForAccountCatalog} from './account-catalog';
import {showFully,selectDrawerItem,createUserWithFixedAvatar,loginAs} from './helpers';
import {test,expect} from '@playwright/test';
import copy from '../src/platform/ui-copy.json';
import policy from '../src/platform/privacy-policy.json';
const retention=policy.blocks.find(block=>block.text.startsWith('Your account data is kept'))!.text;
const updated=policy.blocks.find(block=>block.text.startsWith('Last updated:'))!.text;

test.beforeEach(async({baseURL})=>{
  if(!baseURL||!['127.0.0.1','localhost'].includes(new URL(baseURL).hostname))throw new Error('Privacy dialog tests require a disposable loopback server.');
});

test('Privacy opens from the bottom of the profile and preserves the profile draft and page underneath',async({page,context,request},info)=>{
  const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
  await loginAs(page,await createUserWithFixedAvatar(request,'Privacy player'));
  const heading=page.getByRole('heading',{name:'Single-player matches',exact:true});
  await page.goto('/portal#local').then(()=>heading.waitFor());
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Preferences',exact:true})).toHaveCount(0);
  await expect(heading).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('privacy-local-page.png')});
  const before=page.url(),pages=context.pages().length;
  await selectDrawerItem(page,'account');
  await page.getByRole('button',{name:'Edit profile',exact:true}).click();
  const draft=page.getByRole('textbox',{name:'Display name',exact:true});
  const profile=page.getByTestId('account-profile-card');
  await draft.fill('Unsubmitted privacy profile draft').then(()=>showFully(profile));
  await expect(draft).toBeInViewport({ratio:1});
  await page.getByRole('button',{name:'Privacy',exact:true}).click();
  const content=page.getByTestId('privacy-policy-content');
  await expect(content).toBeVisible();
  await expect(page.getByRole('heading',{name:'Privacy Policy for BuildPlay',exact:true})).toBeVisible();
  await expect(content).toContainText(updated);
  await expect(content).toContainText('BuildPlay asks for permission at the first reportable error.');
  await expect(content).toContainText('Turning reports off deletes pending automatic reports.');
  await expect(content).toContainText('Automatic reports have rate limits and duplicate suppression.');
  await expect(content).toContainText('OpenAI Codex');
  await expect(content).toContainText('are removed when account deletion completes.');
  await expect(content).toContainText('You can undo the request for 24 hours');
  await expect(content.getByRole('link',{name:'admin@buildplay.fun'})).toBeAttached();
  expect(context.pages().length).toBe(pages);expect(page.url()).toBe(before);
  const theme=await content.evaluate(node=>{for(let element:Element|null=node;element;element=element.parentElement){const color=getComputedStyle(element).backgroundColor;if(color!=='rgba(0, 0, 0, 0)'&&color!=='transparent')return color;}return '';});
  expect(theme).toBe('rgb(23, 28, 42)');
  await expect(page.getByTestId('bug-report-button')).toHaveCount(0);
  await page.screenshot({path:info.outputPath('privacy-modal.png')});
  await content.getByRole('link',{name:'admin@buildplay.fun'}).scrollIntoViewIfNeeded();
  await expect(content.getByRole('link',{name:'admin@buildplay.fun'})).toBeVisible();
  const footer=policy.blocks.find(block=>block.kind==='footer')!.text;
  await showFully(content.getByText(footer,{exact:true}));
  await expect(content.getByRole('link',{name:'admin@buildplay.fun'})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('privacy-modal-contact.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).last().click();
  await expect(content).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toBeVisible();
  await showFully(profile);
  await expect(draft).toBeInViewport({ratio:1});
  await expect(profile.getByRole('button',{name:'Save',exact:true})).toBeInViewport({ratio:1});
  await expect(draft).toHaveValue('Unsubmitted privacy profile draft');
  await page.screenshot({path:info.outputPath('privacy-restored-draft.png')});
  await page.getByRole('button',{name:'Close dialog',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Single-player matches',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  expect(page.url()).toBe(before);expect(errors).toEqual([]);
});

test('players can read Privacy offline from the translated account dialog',async({page,context,request},info)=>{
  await stubAccountCatalog(context);
  const player=await createUserWithFixedAvatar(request,'Camille Martin');
  await loginAs(page,player);
  await page.goto('/portal').then(()=>waitForAccountCatalog(page));
  await expect(page.getByRole('button',{name:'Privacy',exact:true})).toHaveCount(0);
  await selectDrawerItem(page,'account');
  const saved=page.waitForResponse(response=>response.request().method()==='PATCH'&&
    new URL(response.url()).pathname===`/users/${player.id}`&&response.request().postDataJSON()?.locale==='fr');
  await page.getByTestId('login-language').click();
  await page.getByRole('button').filter({hasText:'Français'}).last().click().then(async()=>{
    expect((await saved).ok()).toBeTruthy();
    await expect(page.locator('html')).toHaveAttribute('lang','fr');
    await expect(page.getByTestId('login-language')).toBeEnabled();
  });
  const picker=page.getByTestId('avatar-picker');
  await page.getByTestId('account-avatar-button').click().then(()=>expectPickerPictures(page));
  await expect(picker.getByRole('button').first()).toBeVisible();
  await showFully(picker);
  await context.setOffline(true);
  await expect(picker.getByRole('button')).toHaveCount(0);
  const privacy=page.getByRole('button',{name:copy.Privacy.fr,exact:true});
  await showFully(privacy);
  await privacy.click();
  const content=page.getByTestId('privacy-policy-content');
  await expect(page.getByRole('heading',{name:(copy as Record<string,Record<string,string>>)['Privacy Policy for BuildPlay'].fr,exact:true})).toBeVisible();
  const phrases=copy as Record<string,Record<string,string>>;
  const usage=policy.blocks.find(block=>block.text.startsWith('Usage and network information.'))!.text;
  const sharing=policy.blocks.find(block=>block.text.startsWith('BuildPlay asks separately'))!.text;
  await showFully(content.getByText(phrases['How we use it'].fr,{exact:true}));
  const usageDisclosure=content.getByText('• '+phrases[usage].fr,{exact:true});
  await expect(usageDisclosure).toContainText('totaux et les tendances.');
  await usageDisclosure.evaluate(node=>node.scrollIntoView({block:'end',behavior:'instant'}));
  await page.screenshot({path:info.outputPath('offline-french-usage.png')});
  for(const source of [sharing,retention]){
    const section=content.getByText(phrases[source].fr,{exact:true});
    await showFully(section);
    if(source===sharing){
      await page.screenshot({path:info.outputPath('offline-french-sharing.png')});
    }
  }
  const footer=policy.blocks.find(block=>block.kind==='footer')!.text;
  await showFully(content.getByText(phrases[footer]?.fr||footer,{exact:true}))
    .then(()=>expect(content.getByRole('link',{name:'admin@buildplay.fun',exact:true})).toBeInViewport({ratio:1}));
  await page.getByRole('button',{name:copy['Close dialog'].fr,exact:true}).last().click();
  await expect(content).toHaveCount(0);
  await expect(page.getByRole('button',{name:copy.Privacy.fr,exact:true})).toBeVisible();
  await expect(privacy).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('offline-french-account-return.png')});
  await page.getByRole('button',{name:copy['Close dialog'].fr,exact:true}).click();
  await expect(page.getByRole('button',{name:copy.Privacy.fr,exact:true})).toHaveCount(0);
});

test('privacy and help are available before sign-in',async({page},info)=>{
  const support=page.getByRole('button',{name:'Support',exact:true});
  await page.goto('/portal').then(()=>expect(support).toBeInViewport({ratio:1}));
  await expect(page.getByRole('button',{name:'Community rules',exact:true})).toBeInViewport({ratio:1});
  await page.screenshot({path:info.outputPath('signed-out-help-actions.png')});
  await page.getByRole('button',{name:'Privacy',exact:true}).click();
  await expect(page.getByTestId('privacy-policy-content')).toBeVisible();
  await page.screenshot({path:info.outputPath('signed-out-privacy-policy.png')});
});
