module.exports = async (win) => {
  const exec = (code) => win.webContents.executeJavaScript(code);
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
    `window.fieldkit('state').then(s=>JSON.parse(s.config).mcpServers.fieldkit)`,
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
 if((await window.fieldkit('state')).prefs.port!==11434)throw Error('Unapproved change');
 click('#apply');await wait(()=>!document.querySelector('#apply'));
 const prefs=(await window.fieldkit('state')).prefs;if(!prefs.favorites.includes('Leaf mask')||prefs.port!==23456)throw Error('Agent approval failed');
 click('[data-section=connections]');await wait(()=>document.querySelector('input[type=password]'));
 await wait(()=>document.querySelectorAll('.cliRow').length===2);
 const port=document.querySelector('#port');if(port.value!=='23456'||!port.checkValidity())throw Error('Custom port not restored');
 await window.fieldkit('key','OpenAlex','test-only');const vault=await window.fieldkit('state');if(!vault.saved.includes('OpenAlex')||JSON.stringify(vault).includes('test-only'))throw Error('Session storage failure');await window.fieldkit('key','OpenAlex','');
 click('[data-section=history]');await wait(()=>document.querySelector('#record'));
 click('[data-section=library]');await wait(()=>document.querySelector('.pick'));
 await window.fieldkit('enable',false);
 click('#chatToggle');await wait(()=>!document.querySelector('#chatPanel').hidden);
 const send=async text=>{
   await wait(()=>!document.querySelector('#sendChat').disabled);
   document.querySelector('#message').value=text;click('#sendChat');
   try{await wait(()=>document.querySelector('#approveTask'))}catch{throw Error('No approval for '+text)}
 };
 await send('/favorite ESM3');
 if((await window.fieldkit('state')).prefs.favorites.includes('ESM3'))throw Error('Premature approval');
 click('#approveTask');await wait(()=>!document.querySelector('#sendChat').disabled);
 if(!(await window.fieldkit('state')).prefs.favorites.includes('ESM3'))throw Error('Missing favorite');
 await send('/provider Biohub');click('#approveTask');await wait(()=>document.querySelector('#allProviders'));
 await send('/demo Specimen palette');click('#approveTask');await wait(()=>document.querySelector('#export'));
 await send('/unfavorite ESM3');click('#discardTask');
 if(!(await window.fieldkit('state')).prefs.favorites.includes('ESM3'))throw Error('Discard changed state');
 await window.fieldkit('key','OpenAlex','test-only');
 try{await window.fieldkit('chat','local','/search test-only');throw Error('Secret accepted')}catch(e){if(!e.message.includes('Possible secret'))throw e;}
 await window.fieldkit('key','OpenAlex','');click('#hideChat');
 if(document.documentElement.scrollWidth>innerWidth)throw Error('Layout overflow');
 })()`);
};
