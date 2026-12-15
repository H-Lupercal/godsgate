module.exports = async (win) => {
  const exec = (code) => win.webContents.executeJavaScript(code);
  const capture = async (name) => {
    if (!require("electron").app.isPackaged && process.env.DYOHELIX_QA_DIR) {
      await new Promise((r) => setTimeout(r, 300));
      require("node:fs").writeFileSync(
        require("node:path").join(process.env.DYOHELIX_QA_DIR, name + ".png"),
        (await win.webContents.capturePage()).toPNG(),
      );
    }
  };
  await exec(`(async()=>{
 const wait=async test=>{for(let i=0;i<100;i++){if(test())return;await new Promise(r=>setTimeout(r,50))}throw Error('Control did not appear: '+test)};
 const click=s=>document.querySelector(s).click();
 await wait(()=>document.querySelectorAll('.row').length>=10);
 await new Promise(r=>setTimeout(r,250));
 if(!document.querySelector('#demo'))throw Error('Missing offline demo');
 click('#demo');await wait(()=>document.querySelector('#classify'));
 const image=document.querySelector('#photo'),rect=image.getBoundingClientRect();
 for(const x of [0.15,0.65])image.dispatchEvent(new MouseEvent('click',{clientX:rect.left+x*rect.width,clientY:rect.top+rect.height*0.57}));
 click('#classify');await wait(()=>document.querySelector('#export'));click('#resetImage');
 const search=document.querySelector('#search');search.value='Quercus robur';search.dispatchEvent(new Event('input'));search.value='GBIF';search.dispatchEvent(new Event('input'));
 await wait(()=>document.querySelectorAll('.row').length===1);
 click('.star');await wait(()=>document.querySelector('.star[aria-pressed=true]'));
 click('.pick');await wait(()=>document.querySelector('#query'));
 click('[data-section=providers]');await wait(()=>document.querySelectorAll('.providerCard').length===9);
 click('[data-provider="Biohub"]');await wait(()=>document.querySelectorAll('.row').length===27);
 click('[data-name="ESM3"]');if(document.querySelector('#run')||!document.querySelector('#site'))throw Error('External model marked runnable');
 const filter=document.querySelector('#search');filter.value='Census';filter.dispatchEvent(new Event('input'));
 await wait(()=>document.querySelectorAll('.row').length===1 && document.querySelector('[data-name="CELLxGENE Census"]'));
 click('#allProviders');await wait(()=>document.querySelector('.providerCard'));
 click('[data-provider="Google DeepMind"]');await wait(()=>document.querySelector('[data-name="AlphaFold DB"]'));
 click('[data-name="AlphaFold DB"]');await wait(()=>document.querySelector('#query'));
 click('[data-section=agent]');await wait(()=>document.querySelector('#enable'));click('#enable');await wait(()=>document.querySelector('#copy'));
 })()`);
  const { app } = require("electron");
  const { rpc } = require("./agent.cjs");
  const config = await exec(
    `window.dyohelix('state').then(s=>JSON.parse(s.config).mcpServers.dyohelix)`,
  );
  if (config.command !== process.execPath)
    throw Error("MCP must use the current installation");
  const reply = rpc(
    {
      id: 4,
      method: "tools/call",
      params: {
        name: "prepare_setup",
        arguments: { favorites: ["Leaf mask"], port: 23456 },
      },
    },
    app.getPath("userData"),
  );
  if (!reply.result) throw Error("Agent setup queue failed");
  await exec(`(async()=>{
 const wait=async test=>{for(let i=0;i<100;i++){if(test())return;await new Promise(r=>setTimeout(r,50))}throw Error('Control did not appear: '+test)};
 const click=s=>document.querySelector(s).click();
 click('#refresh');await wait(()=>document.querySelector('#apply'));
 if((await window.dyohelix('state')).prefs.port!==11434)throw Error('Unapproved change');
 click('#apply');await wait(()=>!document.querySelector('#apply'));
 const prefs=(await window.dyohelix('state')).prefs;if(!prefs.favorites.includes('Leaf mask')||prefs.port!==23456)throw Error('Agent approval failed');
 click('[data-section=connections]');await wait(()=>document.querySelector('input[type=password]'));
 await wait(()=>document.querySelectorAll('.cliRow').length===2);
 const port=document.querySelector('#port');if(port.value!=='23456'||!port.checkValidity())throw Error('Custom port not restored');
 await window.dyohelix('key','OpenAlex','test-only');const vault=await window.dyohelix('state');if(!vault.saved.includes('OpenAlex')||JSON.stringify(vault).includes('test-only'))throw Error('Session storage failure');await window.dyohelix('key','OpenAlex','');
 click('[data-section=history]');await wait(()=>document.querySelector('#record'));
 click('[data-section=library]');await wait(()=>document.querySelector('.pick'));
 await window.dyohelix('enable',false);
 click('#chatToggle');await wait(()=>!document.querySelector('#chatPanel').hidden);
 const send=async text=>{
   await wait(()=>!document.querySelector('#sendChat').disabled);
   document.querySelector('#message').value=text;click('#sendChat');
   try{await wait(()=>document.querySelector('#approveTask'))}catch{throw Error('No approval for '+text)}
 };
 await send('/favorite ESM3');
 if((await window.dyohelix('state')).prefs.favorites.includes('ESM3'))throw Error('Premature approval');
 click('#approveTask');await wait(()=>!document.querySelector('#sendChat').disabled);
 if(!(await window.dyohelix('state')).prefs.favorites.includes('ESM3'))throw Error('Missing favorite');
 await send('/provider Biohub');click('#approveTask');await wait(()=>document.querySelector('#allProviders'));
 await send('/demo Specimen palette');click('#approveTask');await wait(()=>document.querySelector('#export'));
 await send('/unfavorite ESM3');click('#discardTask');
 if(!(await window.dyohelix('state')).prefs.favorites.includes('ESM3'))throw Error('Discard changed state');
 await window.dyohelix('key','OpenAlex','test-only');
 try{await window.dyohelix('chat','local','/search test-only');throw Error('Secret accepted')}catch(e){if(!e.message.includes('Possible secret'))throw e;}
 await window.dyohelix('key','OpenAlex','');click('#hideChat');
 if(document.documentElement.scrollWidth>innerWidth)throw Error('Layout overflow');
 click('[data-section=projects]');await wait(()=>document.querySelector('#sampleTable'));click('#sampleTable');await wait(()=>document.querySelector('.fk-file'));
 const ctx=await Workbench.context();if((await ctx.table(ctx.file.id)).length!==6)throw Error('Sample project failed');
 click('#chatToggle');await send('/analyze summary');click('#approveTask');await wait(()=>!document.querySelector('#sendChat').disabled);
 if(!(await Workbench.context()).project.files.some(x=>x.name==='Table summary.csv'))throw Error('Missing approved summary');
 click('#hideChat');
 const area=document.querySelector('.fk-projects');const dt=new DataTransfer();dt.items.add(new File(['name,count'+String.fromCharCode(10)+'oak,6'],'counts.csv'));area.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}));await wait(()=>document.querySelector('.fk-current strong')?.textContent==='counts.csv');
 if(!(await window.pdfReady).getDocument||!(await window.h5Ready).File||!window.UTIF.decode)throw Error('Reader libraries not loaded');
 for(const page of ['viewers','charts','flows','papers','models','apps','discover','extensions']){
  await show(page,ctx.file.id);const root=document.querySelector('.fk-'+page);
  await wait(()=>root.querySelector('button'));await new Promise(r=>setTimeout(r,120));
  if(root.innerText.length<40||root.innerText.includes('Could not complete the action'))throw Error('Incomplete '+page);
  if(page==='viewers'&&!root.querySelector('table'))throw Error('Table not rendered');
  if(page==='charts'&&!root.querySelector('svg'))throw Error('Chart not rendered');
  if(page==='flows'){
    const graph={version:1,name:'Sites',nodes:[{id:'input',type:'table'},{id:'out',type:'count',from:'input',column:'plot'}]};
    click('#chatToggle');await send('/workflow '+JSON.stringify(graph));click('#approveTask');await wait(()=>!document.querySelector('#sendChat').disabled);click('#hideChat');
    const panel=document.querySelector('.fk-flows');if(!panel.innerText.includes('Count by value'))throw Error('Workflow not loaded');
    const source=[...panel.querySelectorAll('select')].find(s=>[...s.options].some(o=>o.value===ctx.file.id));source.value=ctx.file.id;source.dispatchEvent(new Event('change'));
    await new Promise(r=>setTimeout(r,100));[...panel.querySelectorAll('button')].find(b=>b.innerText==='Run workflow').click();await wait(()=>panel.innerText.includes('Finished 2 steps'));
  }
 }
 })()`);
  const pdf = await win.webContents.printToPDF({ pageSize: "A4" });
  const result = await exec(
    `(async()=>{const k=await Workbench.context();const file=await k.save('Page.pdf',new Uint8Array([${Array.from(pdf).join(",")}]));await show('viewers',file.id);return document.querySelector('.fk-viewers').innerText.includes('Static preview')})()`,
  );
  if (!result) throw Error("PDF rendering failed");
  if (process.env.DYOHELIX_QA_DIR && !require("electron").app.isPackaged) {
    for (const name of [
      "projects",
      "charts",
      "flows",
      "apps",
      "models",
      "discover",
      "papers",
      "extensions",
    ]) {
      await exec(
        `(async()=>{const k=await Workbench.context();await show('${name}',k.project.files[0].id)})()`,
      );
      await capture(name);
    }
  }
};
