// Optional live-browser acceptance of the private chats on a scratch board (never your own: it sends messages).
//   python -m board start --init-only --data-dir work/scratch --port 8798, then the same line without --init-only
//   BOARD_TEST_URL=http://127.0.0.1:8798 node --test tests/private-chat.browser.cjs
// NODE_PATH supplies Playwright; BROWSER_EXECUTABLE picks an installed browser; BOARD_SCREENSHOT_DIR keeps pictures.
const {test,before,after}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
let chromium,browser;
const base=process.env.BOARD_TEST_URL;
const enabled=!!base;
if(enabled){
  const url=new URL(base);
  assert.equal(url.protocol,'http:');assert.equal(url.hostname,'127.0.0.1');
  ({chromium}=require('playwright'));
}
before(async()=>{if(enabled)browser=await chromium.launch({headless:true,...(process.env.BROWSER_EXECUTABLE?{executablePath:process.env.BROWSER_EXECUTABLE}:{})});});
after(async()=>{await browser?.close();});
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4l8AAAAASUVORK5CYII=','base64');
const upload={name:'example.png',mimeType:'image/png',buffer:png};

async function pageAt(width=1440,theme='default'){
  const page=await browser.newPage({viewport:{width,height:940}});
  await page.addInitScript(theme=>{localStorage.setItem('dockOpen','1');localStorage.setItem('boardTheme',theme);},theme);
  await page.goto(base);await page.locator('#room-roster .roster-face').first().waitFor({state:'attached'});
  page.team=await page.evaluate(()=>BoardIdentity.team);
  return page;
}
const box=page=>page.locator('#private-chat');
const input=page=>page.locator('#private-text');
const face=(page,peer)=>page.locator(`#private-chat .private-peers button[data-peer="${peer}"]`);
const thumbs=page=>page.locator('#private-attach .thumb');
const url=peer=>'**/api/private?peer='+peer;
// The way a person gets there: a face in the room, its card, one button. On a phone the face is enough.
async function talkTo(page,peer){
  await page.locator(`#room-roster .roster-face[data-avatar-id="${peer}"]`).click();
  if(!await box(page).isVisible())await page.locator('.person-main').click();
  await box(page).waitFor();
}

test('one draft per person, the draft for everybody, Enter, Shift+Enter, IME and a failed send',{skip:!enabled},async t=>{
  const page=await pageAt();const errors=[];page.on('pageerror',error=>errors.push(error.message));
  try{
    const [first,second]=page.team;
    if(!second)return t.skip('one assistant on this board');
    await page.locator('#room-text').fill('Draft for everybody');
    await talkTo(page,first);
    await input(page).fill('Draft for the first');
    await face(page,second).click();assert.equal(await input(page).inputValue(),'');
    await input(page).fill('Draft for the second');
    await face(page,first).click();assert.equal(await input(page).inputValue(),'Draft for the first');
    await input(page).press('Shift+Enter');assert.equal(await input(page).inputValue(),'Draft for the first\n');
    await input(page).dispatchEvent('keydown',{key:'Enter',isComposing:true,keyCode:229});
    assert.equal(await input(page).inputValue(),'Draft for the first\n');
    const text='Example message '+Date.now();await input(page).fill(text);
    await page.route(url(first),async route=>{
      if(route.request().method()==='POST')await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:'Example retry error'})});
      else await route.continue();
    });
    await input(page).press('Enter');await box(page).getByRole('status').filter({hasText:'Example retry error'}).waitFor();
    assert.equal(await input(page).inputValue(),text,'a failed send keeps the words');
    await page.unroute(url(first));await input(page).press('Enter');
    await page.locator('#private-chat .room-body').filter({hasText:text}).waitFor();assert.equal(await input(page).inputValue(),'');
    await face(page,second).click();assert.equal(await input(page).inputValue(),'Draft for the second');
    assert.equal(await page.locator('#private-chat .room-body').filter({hasText:text}).count(),0,'the other one does not see it');
    await page.getByRole('button',{name:'返回讨论室',exact:true}).click();
    assert.equal(await box(page).isVisible(),false);
    assert.equal(await page.locator('#room-text').inputValue(),'Draft for everybody');
    assert.equal(await page.locator('#room-threads .room-body').filter({hasText:text}).count(),0,'nor does the room');
    assert.deepEqual(errors,[]);
  }finally{await page.close();}
});

test('pictures: pick, paste, drop, one set per person, remove, viewer and focus',{skip:!enabled},async t=>{
  const page=await pageAt();
  try{
    const [first,second]=page.team;
    if(!second)return t.skip('one assistant on this board');
    await talkTo(page,first);
    await page.locator('#private-chat input[type=file]').setInputFiles(upload);
    assert.equal(await thumbs(page).count(),1);
    await face(page,second).click();assert.equal(await thumbs(page).count(),0);
    await face(page,first).click();assert.equal(await thumbs(page).count(),1);
    await page.getByRole('button',{name:'移除这份附件',exact:true}).click();
    assert.equal(await thumbs(page).count(),0);
    await input(page).evaluate((node,bytes)=>{
      const clipboard=new DataTransfer();clipboard.items.add(new File([new Uint8Array(bytes)],'pasted.png',{type:'image/png'}));
      node.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clipboard,bubbles:true,cancelable:true}));
    },[...png]);
    assert.equal(await thumbs(page).count(),1);
    await page.locator('#private-chat form').evaluate((form,bytes)=>{
      const data=new DataTransfer();data.items.add(new File([new Uint8Array(bytes)],'dropped.png',{type:'image/png'}));
      form.dispatchEvent(new DragEvent('drop',{dataTransfer:data,bubbles:true,cancelable:true}));
    },[...png]);
    assert.equal(await thumbs(page).count(),2);
    const posted=page.waitForResponse(r=>r.url().includes('/api/private?peer='+first)&&r.request().method()==='POST');
    await page.locator('#private-chat button[type=submit]').click();
    const receipt=await posted;assert.equal(receipt.status(),201);const messageId=(await receipt.json()).post.id;
    const image=page.locator(`#private-chat [data-private-message-id="${messageId}"] .room-images button`).last();
    await image.waitFor();await image.click();
    const dialog=page.locator('dialog.room-image-dialog');await dialog.waitFor();
    assert.equal(await dialog.locator('.room-image-close').evaluate(el=>el===document.activeElement),true);
    const src=await dialog.locator('img').getAttribute('src');assert.ok(src.startsWith('/api/private/image?peer='+first+'&name='));
    assert.equal((await page.request.get(base+src)).status(),200);
    assert.equal((await page.request.get(base+src.replace('peer='+first,'peer='+second))).status(),404,'a picture belongs to one chat');
    await page.keyboard.press('Escape');assert.equal(await dialog.isVisible(),false);
    assert.equal(await image.evaluate(el=>el===document.activeElement),true,'the focus goes back to the picture');
    assert.equal(await box(page).isVisible(),true,'Escape closes the picture, not the chat');
    await face(page,second).click();
    assert.equal(await page.locator(`#private-chat [data-private-message-id="${messageId}"]`).count(),0);
  }finally{await page.close();}
});

for(const theme of ['default','pink'])for(const width of [320,768,1024,1440]){
  test(`${theme} ${width}px: the chat fits and the buttons sit clear of the words`,{skip:!enabled},async()=>{
    const page=await pageAt(width,theme);
    try{
      if(!await page.locator('#room-roster .roster-face').first().isVisible())await page.goto(base+'/#discussion');
      await talkTo(page,page.team[0]);
      await input(page).fill('A line long enough to wrap on a narrow phone, so that the box has to grow by itself.');
      const result=await page.evaluate(()=>{
        const box=document.querySelector('#private-chat'),form=box.querySelector('form');
        const rect=name=>{const r=box.querySelector(name).getBoundingClientRect();return {left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width,height:r.height};};
        return {overflow:document.documentElement.scrollWidth-innerWidth,form:form.scrollWidth-form.clientWidth,
          input:rect('#private-text'),pick:rect('.room-pick'),send:rect('.room-submit'),box:{left:form.getBoundingClientRect().left,right:form.getBoundingClientRect().right},height:innerHeight};
      });
      const apart=(a,b)=>a.right<=b.left+.5||b.right<=a.left+.5||a.bottom<=b.top+.5||b.bottom<=a.top+.5;
      assert.ok(result.overflow<=0,'the page does not scroll sideways');assert.ok(result.form<=0,'nor does the form');
      assert.ok(result.box.left>=0&&result.box.right<=width);
      for(const name of ['pick','send']){
        assert.ok(result[name].width>0&&result[name].height>0,name+' is there');
        assert.ok(apart(result.input,result[name]),name+' does not cover the words');
        assert.ok(result[name].bottom<=result.height,name+' is on the screen');
      }
      assert.ok(apart(result.pick,result.send));
      if(process.env.BOARD_SCREENSHOT_DIR)await page.screenshot({path:path.join(process.env.BOARD_SCREENSHOT_DIR,`private-${theme}-${width}.png`)});
    }finally{await page.close();}
  });
}
