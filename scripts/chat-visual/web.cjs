const {chromium,webkit,expect}=require('@playwright/test');
// WebKit snaps glyph bounds to fractional CSS pixels.
const visibleRatio=0.999;
const devices=process.env.MATCHED_SIZES==='true'?{
  iphone:[webkit,393,852,3,326],ipad:[webkit,820,1180,2,380],wide:[webkit,1376,1032,2,0],
}:{
  iphone:[webkit,393,852,3,326],pixel:[chromium,412,915,420/160,346],
  ipad:[webkit,820,1180,2,380],laptop:[chromium,1440,900,1,0],
};
async function capture(name,[engine,width,height,deviceScaleFactor,keyboard]){
  const browser=await engine.launch();
  const page=await browser.newPage({viewport:{width,height},deviceScaleFactor,isMobile:!!keyboard,hasTouch:!!keyboard});
  // Preserve the remaining checkpoints even if the app throws between shots.
  page.on('pageerror',error=>{
    console.error(name,error);
    process.exitCode=1;
  });
  const shot=async label=>{
    await page.waitForTimeout(350);
    await page.screenshot({path:'shots/web-'+name+'/'+label+'.png'});
  };
  const button=label=>page.getByRole('button',{name:label,exact:true});
  // The inbox and transcript are polled separately. A matching bubble on
  // the right doesn't mean the conversation preview on the left is ready.
  async function waitForInbox(preview){
    if(width<820)return;
    const rows=page.getByText(preview,{exact:true});
    await expect.poll(()=>rows.evaluateAll(elements=>elements.some(el=>{
      const box=el.getBoundingClientRect();
      return box.width>0 && box.height>0 && box.left>=0 && box.right<=330;
    })),{timeout:15000,message:'Waiting for inbox preview: '+preview}).toBe(true);
  }
  try{
    // Match the paired inventory's configured inbox without loading a live
    // identity client. Contact selection is exercised by the contact journeys.
    await page.addInitScript(()=>{window.google={accounts:{oauth2:{}}};});
    await page.goto('http://127.0.0.1:8734/static/app/');
    const input=page.getByRole('textbox',{name:'Message',exact:true});
    await expect(input).toBeVisible();
    await expect(page.getByTestId('chat-transcript').getByText('Good morning',{exact:true})).toBeVisible();
    const header=page.getByTestId('chat-bar');
    const photo=header.getByTestId('cosmetic-frame-frame-tide').getByTestId('player-picture');
    await expect(photo).toBeVisible();
    await expect(header.getByTestId('profile-backdrop-image')).toBeVisible();
    await header.locator('img').evaluateAll(images=>Promise.all(images.map(img=>img.decode())));
    await waitForInbox('Good morning');
    if(width>=820)await expect(button('Import Google contacts')).toBeEnabled();
    await shot('01-history');
    const thread=page.getByTestId("chat-transcript");
    const pinned=page.getByTestId("chat-pinned-day");
    await expect(pinned).toHaveText("Yesterday");
    const bar=await page.getByTestId("chat-bar").boundingBox();
    if(width>=820){
      expect(bar.x).toBeCloseTo(330,0);
      await expect(page.getByRole('button',{name:'New chat',exact:true})).toBeInViewport({ratio:visibleRatio});
    }
    expect(Math.abs((await pinned.boundingBox()).y-bar.y-bar.height)).toBeLessThan(2);
    async function chronological(){
      let bottom=bar.y+bar.height;
      for(const text of ["Yesterday","Hi from yesterday","Today","Good morning"]){
        const row=(text==="Yesterday"?pinned:thread).getByText(text,{exact:true});
        await expect(row).toBeInViewport({ratio:visibleRatio});
        const box=await row.boundingBox();
        expect(box.y).toBeGreaterThanOrEqual(bottom);
        bottom=box.y+box.height;
      }
    }
    await chronological();
    await input.click();
    // Browser automation has no OS keyboard. Model the remaining viewport.
    await page.setViewportSize({width,height:height-keyboard});
    await input.fill('Typing a reply');
    await chronological();
    await expect(input).toHaveValue('Typing a reply');
    await expect(button('Send')).toBeEnabled();
    await shot('02-keyboard');
    await expect(input).toBeInViewport({ratio:visibleRatio});
    await expect(button('Send')).toBeInViewport({ratio:visibleRatio});
    await button('Send').click();
    await page.setViewportSize({width,height});
    await expect(page.getByTestId('chat-transcript').getByText('Typing a reply',{exact:true})).toBeVisible();
    await waitForInbox('Typing a reply');
    await expect(input).toHaveValue('');
    await expect(button('Send')).toBeDisabled();
    await shot('03-sent');
    for(const [label,control,preview] of [['05-photo','Open photo','Photo'],['06-video','Play video','Video'],['07-audio','tone.wav','tone.wav']]){
      await button('Menu').click();
      await expect(button('Send to Ada')).toBeVisible();
      if(label==='05-photo')await shot('04-preview');
      await button('Send to Ada').click();
      await expect(button(control)).toBeVisible();
      await waitForInbox(preview);
      await shot(label);
      await button(control).click();
      const dialog=page.getByRole('dialog');
      await expect(dialog.locator(label==='05-photo'?'img':label==='06-video'?'video':'audio').first()).toBeVisible();
      if(label==='07-audio'){
        const player=dialog.locator('audio');
        // WebKit can keep the loading spinner visible after duration is known.
        await expect.poll(()=>player.evaluate(audio=>
          !audio.error && Number.isFinite(audio.duration) && audio.duration>0 &&
          (audio.networkState!==HTMLMediaElement.NETWORK_LOADING ||
            audio.readyState===HTMLMediaElement.HAVE_ENOUGH_DATA)
        ),{timeout:15000,message:'Waiting for the audio timeline to finish loading'}).toBe(true);
      }
      if(process.env.MATCHED_SIZES==='true' && label==='06-video'){
        const player=dialog.locator('video');
        const checkpoint=1;
        // Let playback reach the checkpoint before pausing. Seeking forward
        // as WebKit starts playback can leave the timeline at the first frame.
        await expect.poll(()=>player.evaluate(video=>video.currentTime),{
          message:'Waiting for video playback to reach one second',
        }).toBeGreaterThanOrEqual(checkpoint);
        // A pending WebKit pause can overwrite the seek position. Wait for
        // the pause event before setting the comparison frame.
        await player.evaluate(async video=>{
          if(video.paused)return;
          await new Promise((resolve,reject)=>{
            const controller=new AbortController();
            const timeout=setTimeout(()=>{
              controller.abort();
              reject(new Error(`Video did not finish pausing at ${video.currentTime}s`));
            },5000);
            video.addEventListener('pause',()=>{
              clearTimeout(timeout);
              resolve();
            },{once:true,signal:controller.signal});
            video.pause();
          });
        });
        await player.evaluate((video,time)=>{video.currentTime=time;},checkpoint);
        await expect.poll(()=>player.evaluate((video,time)=>({
          paused:video.paused,
          seeking:video.seeking,
          readyState:video.readyState,
          currentTime:video.currentTime,
          decoded:video.readyState>=HTMLMediaElement.HAVE_CURRENT_DATA,
          atCheckpoint:Math.abs(video.currentTime-time)<.02,
        }),checkpoint),{
          message:'Waiting for the paused, decoded video frame at one second',
        }).toMatchObject({paused:true,seeking:false,decoded:true,atCheckpoint:true});
      }
      await shot(label+'-viewer');
      await button('Close dialog').click();
    }
    await button('Menu').click();
    const transcript=page.getByTestId('chat-transcript');
    await expect(transcript.getByText('Scroll message 30',{exact:true})).toBeInViewport();
    await waitForInbox('Scroll message 30');
    await shot('08-long');
    await expect(pinned).toHaveText('Today');
    await expect(pinned).toBeInViewport({ratio:visibleRatio});
    await transcript.evaluate(el=>el.scrollTop=0);
    await expect(pinned).toHaveText('Yesterday');
    await chronological();
    await shot('09-scroll');
    const emoji=button('Emoji');
    const choices=['🐶','🐱','🐰','🦊','🐼','🐯'].map(button);
    await expect(emoji).toHaveAttribute('aria-expanded','false');
    await emoji.click();
    await expect(emoji).toHaveAttribute('aria-expanded','true');
    for(const choice of choices){
      await expect(choice).toBeEnabled();
      await expect(choice).toBeInViewport({ratio:visibleRatio});
    }
    await expect(input).toBeInViewport({ratio:visibleRatio});
    await expect(button('Send')).toBeInViewport({ratio:visibleRatio});
    await shot('10-emoji');
    await emoji.click();
    await expect(emoji).toHaveAttribute('aria-expanded','false');
    for(const choice of choices)await expect(choice).toHaveCount(0);
    // Send from history. The first tone is near the top and must not
    // stand in for the newly shared attachment below the last message.
    await expect(pinned).toHaveText('Yesterday');
    await button('Menu').click();
    await button('Send to Ada').click();
    const files=transcript.getByRole('button',{name:'tone.wav',exact:true});
    await expect(files).toHaveCount(2,{timeout:15000});
    await expect(files.last()).toBeInViewport({ratio:visibleRatio});
    await expect(files.first()).not.toBeInViewport();
    await expect(pinned).toHaveText('Today');
    await waitForInbox('tone.wav');
  }catch(error){await shot('error');throw error;}
  finally{await browser.close();}
}
(async()=>{
  for(const [name,device] of Object.entries(devices)){
    try{await capture(name,device);}catch(error){console.error(name,error);process.exitCode=1;}
  }
})();
