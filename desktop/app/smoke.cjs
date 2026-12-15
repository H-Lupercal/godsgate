module.exports = async (win) => {
  const exec = (code) => win.webContents.executeJavaScript(code);
  await exec(`(async()=>{
 const wait=async test=>{for(let i=0;i<100;i++){if(test())return;await new Promise(r=>setTimeout(r,50))}throw Error('Control did not appear: '+test)};
 const click=s=>document.querySelector(s).click();
 await wait(()=>document.querySelectorAll('.row').length>=10);
 await new Promise(r=>setTimeout(r,250));
 const search=document.querySelector('#search');search.value='Dudleya';search.dispatchEvent(new Event('input'));search.value='GBIF';search.dispatchEvent(new Event('input'));
 await wait(()=>document.querySelectorAll('.row').length===1);
 click('.star');await wait(()=>document.querySelector('.star[aria-pressed=true]'));
 click('.pick');await wait(()=>document.querySelector('#query'));
 click('[data-section=agent]');await wait(()=>document.querySelector('#enable'));click('#enable');await wait(()=>document.querySelector('#copy'));
 click('[data-section=connections]');await wait(()=>document.querySelector('input[type=password]'));
 await window.fieldkit('key','OpenAlex','test-only');const vault=await window.fieldkit('state');if(!vault.saved.includes('OpenAlex')||JSON.stringify(vault).includes('test-only'))throw Error('Session storage failure');await window.fieldkit('key','OpenAlex','');
 click('[data-section=history]');await wait(()=>document.querySelector('#record'));
 click('[data-section=library]');await wait(()=>document.querySelector('.pick'));
 await window.fieldkit('enable',false);
 if(document.documentElement.scrollWidth>innerWidth)throw Error('Layout overflow');
 })()`);
};
