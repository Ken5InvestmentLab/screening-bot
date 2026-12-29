// Same data-free source is used by local and CI builds. No private/reports input.
import fs from 'node:fs/promises';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';import {createHash} from 'node:crypto';import {patchLegacy} from './new-a-ui-source/patch-legacy-interactions.mjs';
import {buildNewAMemberFrame} from './build-new-a-member-frame.mjs';
const gate=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..'),source=path.join(gate,'scripts/new-a-ui-source'),out=path.join(gate,'public/new-a-assets');
const flag=process.argv.indexOf('--baseline-root'),baseline=flag<0?path.resolve(gate,'..'):path.resolve(process.argv[flag+1]),contract=JSON.parse(await fs.readFile(path.join(gate,'scripts/new-a-code-contract.json'),'utf8'));
const lf=text=>text.replace(/\r\n?/g,'\n'),assetBytes=(bytes,item)=>item.normalization==='LF_UTF8'?Buffer.from(lf(bytes.toString('utf8'))):bytes;
const html=lf(await fs.readFile(path.join(source,'frame.html'),'utf8'));assert(!/data-date=|data-entry-open=|"rows"\s*:|\d{4}-\d{2}-\d{2}|<tbody>\s*<tr/.test(html),'Frame must be data-free');
// Complete preflight before changing any generated/public file.
assert.equal(contract.schema,'NEW_A_CODE_RELEASE_CONTRACT_V1');assert.equal(contract.private_source,'EXISTING_CLOUD_D1_ONLY');assert.equal(contract.calculation,'OWNER_BROWSER_WEB_WORKER');assert(Buffer.byteLength(html)<=128*1024,'Frame size budget');
const noData=/(?:data-(?:date|entry-open|d5-close|d6-open)\s*=|"(?:rows|episodes|quotes|watches|intents)"\s*:\s*\[\s*\{|\d{4}-\d{2}-\d{2})/;
async function inspectSource(dir,rel=''){const result=[];for(const e of await fs.readdir(dir,{withFileTypes:true})){const r=path.posix.join(rel,e.name),p=path.join(dir,e.name);if(e.isDirectory())result.push(...await inspectSource(p,r));else{assert(/\.(?:html|mjs|cjs|js)$/.test(r)&&!r.includes('.generated.'),'Code-only source types');const text=await fs.readFile(p,'utf8');assert(Buffer.byteLength(text)<=256*1024&&!noData.test(text),'Data/oversized source rejected');result.push(r);}}return result;}
const sourceFiles=await inspectSource(source);assert.equal(contract.staticAssets.length,11,'Required pinned existing assets');assert.equal(new Set(contract.staticAssets.map(i=>i.target)).size,11,'Duplicate static targets');
for(const i of contract.staticAssets){assert(/^reports\/(?:weak-early-beta-(?:theme-init|scenarios|interactions)\.js|report-assets\/[a-z0-9-]+\.png)$/.test(i.source),'Invalid source path');assert(/^(?:weak-early-beta-(?:theme-init|scenarios)\.js|new-a-legacy-interactions\.generated\.js|report-assets\/[a-z0-9-]+\.png)$/.test(i.target),'Invalid target path');assert.equal(i.normalization,i.source.endsWith('.js')?'LF_UTF8':'BYTES');const bytes=assetBytes(await fs.readFile(path.join(baseline,i.source)),i);assert.equal(createHash('sha256').update(bytes).digest('hex'),i.sha256,'Pinned existing source changed; review required');}
const expected=new Set([...sourceFiles.filter(f=>f.startsWith('assets/')).map(f=>'new-a-assets/'+f.slice(7)),...contract.staticAssets.map(i=>'new-a-assets/'+i.target),'new-a-assets/presentation-adapter.generated.js','new-a-assets/new-a-finite-worker.generated.js']);
// Keep downloadable app artwork separate from the authenticated UI assets.
// Validate all bytes before writing anything, just like the pinned legacy logos.
const appIcons = [
  ['cloud-180.png',180,'6dfd1919e74888b446ab9952557757ba894aec39fc6c2c8bb99e763d6c1fdcd7'],
  ['cloud-192.png',192,'7b04eda8d3bf41e831c6aedf8596cdfb1f66ec7b5a0c82342d74d1836fcc37ba'],
  ['cloud-512.png',512,'c393e873ea3a8d1a5cf9910b6cd664c30e95ea5e75f0306f5eba2e0952474e3a'],
  ['cloud-maskable-512.png',512,'0a2b086f6dbcaa344b1c02ceeb51d41171a4c68f9b61c0e4af025094c5734e88'],
];
const iconDir = path.join(gate,'scripts/cloud-app-icons');
const iconFiles = new Map();
assert.deepEqual((await fs.readdir(iconDir)).sort(), appIcons.map(([name]) => name).sort());
for (const [name, size, pin] of appIcons) {
  const sourceFile = path.join(iconDir,name);
  assert((await fs.lstat(sourceFile)).isFile(), 'Regular app icon required');
  const bytes = await fs.readFile(sourceFile);
  assert.equal(createHash('sha256').update(bytes).digest('hex'),pin,'Unreviewed app icon');
  assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  assert(bytes.readUInt32BE(16)===size && bytes.readUInt32BE(20)===size && bytes[25]===2,'Expected square RGB app icon');
  const target = 'new-a-assets/report-assets/' + name;
  assert(!expected.has(target),'Duplicate app icon target');
  expected.add(target);
  iconFiles.set(target,bytes);
}
const oldKnown=/^(?:weak_early_beta_(?:latest|analytics|guide|silence|dive|shadow|fusion|balance)(?:_free)?\.html|weak_early_beta_data_.*\.json|weak-early-beta-(?:interactions|scenarios|theme-init|push|service-worker)\.js|report-(?:interactions|theme-init)\.js|report-assets\/(?:cloud-logo|discord|coconala|x)-(?:dark|light)\.png)$/;
async function inspectPublic(dir,rel=''){let entries;try{entries=await fs.readdir(dir,{withFileTypes:true});}catch(e){if(e.code==='ENOENT')return;throw e;}for(const e of entries){const r=path.posix.join(rel,e.name);if(e.isDirectory())await inspectPublic(path.join(dir,e.name),r);else assert(expected.has(r)||oldKnown.test(r),'Unexpected existing public asset; no output changed');}}
await inspectPublic(path.join(gate,'public'));
assert.equal(contract.compatibilityAssets?.length,2);for(const i of contract.compatibilityAssets){assert(/^reports\/weak-early-beta-(?:service-worker|push)\.js$/.test(i.source)&&/^weak-early-beta-(?:service-worker|push)\.js$/.test(i.target));assert.equal(i.normalization,'LF_UTF8');const bytes=assetBytes(await fs.readFile(path.join(baseline,i.source)),i);assert.equal(createHash('sha256').update(bytes).digest('hex'),i.sha256,'Pinned compatibility code changed');}
const readHtml=name=>fs.readFile(path.join(source,name),'utf8').then(lf);
const [guideBody,settingsBody,historyBody,settingsDialogCode]=await Promise.all(['guide-body.html','settings-body.html','history-body.html','settings-dialog.js'].map(readHtml));
const pages={latest:'ダッシュボード',analytics:'アナリティクス',guide:'ヘルプ',silence:'Silence',dive:'Dive',shadow:'Shadow',fusion:'Fusion',balance:'Balance',settings:'設定'};
const routes=['/','/report','/index.html','/research-a',...Object.keys(pages).flatMap(p=>p==='settings'?['/weak_early_beta_settings.html']:['/weak_early_beta_'+p+'.html','/weak_early_beta_'+p+'_free.html'])];
const loadStatus=(message='')=>'<section class="panel cloud-load-panel" id="new-a-load-panel"'+(message?'':' hidden')+'><progress id="new-a-load-progress" aria-label="読み込み状況"'+(message?'':' hidden')+'></progress><p id="new-a-load-message" role="status">'+message+'</p><button type="button" class="settings-secondary" id="new-a-load-retry" hidden>再試行</button></section>';
const home='<div class="page-heading"><h1>ダッシュボード</h1><div id="new-a-operating-level"></div></div>'+loadStatus('対象日の銘柄を読み込んでいます。')+'<div id="new-a-dashboard"></div>'+historyBody;
const analytics='<div class="page-heading"><h1>アナリティクス</h1><div id="new-a-operating-level"></div></div>'+loadStatus('試算の設定を読み込んでいます。')+'<div id="cloud-analytics-content"></div>';
const closeIcon='<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 6L18 18M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
const settingsModal='<dialog id="cloud-settings-dialog" class="cloud-settings-dialog" aria-labelledby="cloud-settings-title"><section class="cloud-settings"><div class="settings-heading"><h2 id="cloud-settings-title">設定</h2><button id="cloud-settings-close" class="settings-close" type="button" aria-label="設定を閉じる">'+closeIcon+'</button></div><p id="cloud-settings-status" role="status" aria-atomic="true"></p><button id="cloud-settings-retry" class="settings-secondary" type="button" hidden>再試行</button><div id="cloud-settings-content"></div></section></dialog>';
const helpModal='<dialog id="cloud-help-dialog" class="cloud-settings-dialog cloud-help-dialog" aria-labelledby="cloud-help-title"><section class="cloud-settings"><div class="settings-heading"><h2 id="cloud-help-title">ヘルプ</h2><button id="cloud-help-close" class="settings-close" type="button" aria-label="ヘルプを閉じる">'+closeIcon+'</button></div>'+guideBody+'</section></dialog>';
const settingsTrigger='aria-haspopup="dialog" aria-controls="cloud-settings-dialog"';
const views={home,analytics,guide:'<section class="panel cloud-help-page" aria-labelledby="cloud-help-page-title"><h1 id="cloud-help-page-title">ヘルプ</h1>'+guideBody+'</section>',settings:settingsBody+loadStatus()};
const ownerStatus='<details class="panel"><summary>運用状況の確認</summary><p class="note">本人用APIへのアクセスだけを確認します。</p><button class="button-link" type="button" id="new-a-owner-access-check">本人アクセスを確認</button><p id="new-a-owner-access-status" role="status" aria-live="polite"></p></details>';
const generated='// Build-only data-free source. Do not commit generated files.\n'+
 'const SHELL='+JSON.stringify(html)+';\n'+
 'const VIEWS='+JSON.stringify(views)+' as Record<string,string>;\n'+
 'const OWNER_STATUS='+JSON.stringify(ownerStatus)+';\n'+
 'const SETTINGS_DIALOG='+JSON.stringify(settingsModal)+';\n'+
 'const HELP_DIALOG='+JSON.stringify(helpModal)+';\n'+
 'const SETTINGS_TRIGGER='+JSON.stringify(settingsTrigger)+';\n'+
 'const PAGES='+JSON.stringify(pages)+' as Record<string,string>;\n'+
 'export const FRAME_PATHS='+JSON.stringify(routes)+' as string[];\n'+
 'export function ownerFrame(path:string,context:{ownerAuthorized:boolean;roleAuthorized:boolean;current:boolean},theme:string="dark",common=false):string{\n'+
 ' if(!context.ownerAuthorized||!context.roleAuthorized||!context.current)throw Error("owner_context_required");\n'+
 ' const key=/^\\/weak_early_beta_(\\w+?)(?:_free)?\\.html$/.exec(path)?.[1]||"latest";\n'+
 ' const view=["analytics","settings","guide"].includes(key)?key:"home";\n'+
 ' const selected="./weak_early_beta_"+(view==="home"?"latest":key)+".html";\n'+
 ' const initialTheme=["light","dark","system"].includes(theme)?theme:"dark";\n'+
 ' const initialThemeScript=initialTheme==="system"?\'<script src="/new-a-assets/initial-display.js"></script>\':"";\n'+
 ' return SHELL.replaceAll("{{INITIAL_THEME}}",initialTheme).replace("{{INITIAL_THEME_SCRIPT}}",initialThemeScript).replaceAll("{{TITLE}}",view==="home"?PAGES.latest:PAGES[key]).replaceAll("{{PAGE}}",view).replace("{{HELP_DIALOG}}",HELP_DIALOG).replace("{{SETTINGS_DIALOG}}",view==="settings"?"":SETTINGS_DIALOG).replace("{{SETTINGS_TRIGGER}}",view==="settings"?"":SETTINGS_TRIGGER).replace("{{VIEW}}",VIEWS[view]+(!common&&path==="/weak_early_beta_latest.html"?OWNER_STATUS:"")).replace(\'class="nav-link" href="\'+selected+\'"\',\'class="nav-link active" aria-current="page" href="\'+selected+\'"\');\n'+
 '}\n';
await buildNewAMemberFrame(gate, html, settingsModal, settingsTrigger, helpModal);
await fs.mkdir(path.join(out,'report-assets'),{recursive:true});
for (const [target, bytes] of iconFiles) await fs.writeFile(path.join(gate,'public',target),bytes);
await fs.mkdir(path.join(gate,'src/research-a'),{recursive:true});await fs.writeFile(path.join(gate,'src/research-a/frame.generated.ts'),generated);
const runtime=generated.replace(' as string[]','').replaceAll(' as Record<string,string>','').replace('path:string,context:{ownerAuthorized:boolean;roleAuthorized:boolean;current:boolean},theme:string="dark",common=false):string','path,context,theme="dark",common=false)');await fs.mkdir(path.join(gate,'.cache/new-a'),{recursive:true});await fs.writeFile(path.join(gate,'.cache/new-a/frame.generated.mjs'),runtime);
const fundamentalTextModule = lf(await fs.readFile(path.join(source,'fundamental-text.cjs'),'utf8'));
function includeFundamentalText(script, specifier) {
  return 'const require = name => {\n'
    + 'if (name !== ' + JSON.stringify(specifier) + ') throw Error("module_not_allowed");\n'
    + 'const module = {exports:{}};\n' + fundamentalTextModule + '\nreturn module.exports;\n};\n'
    + script;
}
const names=[];async function copy(dir,rel=''){for(const entry of await fs.readdir(dir,{withFileTypes:true})){const r=path.posix.join(rel,entry.name),src=path.join(dir,entry.name);if(entry.isDirectory())await copy(src,r);else{assert(/^(?:[a-z0-9-]+\.js|report-assets\/[a-z0-9-]+\.png)$/.test(r),'Unexpected asset');const to=path.join(out,r);await fs.mkdir(path.dirname(to),{recursive:true});const loader=r==='owner-loader.js'||r==='member-loader.js';const script=(loader?settingsDialogCode+'\n':'')+lf(await fs.readFile(src,'utf8'));await fs.writeFile(to,r==='member-presentation.js'?'(()=>{\n'+includeFundamentalText(script,'../fundamental-text.cjs')+'\n})();\n':script);names.push(r);}}}await copy(path.join(source,'assets'));
for(const item of contract.staticAssets){assert(/^reports\/(?:weak-early-beta-(?:theme-init|scenarios|interactions)\.js|report-assets\/[a-z0-9-]+\.png)$/.test(item.source),'Unexpected baseline source');const bytes=assetBytes(await fs.readFile(path.join(baseline,item.source)),item);assert.equal(createHash('sha256').update(bytes).digest('hex'),item.sha256,'Pinned existing source changed; review required');const target=path.join(out,item.target);await fs.mkdir(path.dirname(target),{recursive:true});await fs.writeFile(target,item.patch==='legacy-interactions'?patchLegacy(bytes.toString('utf8')):bytes);names.push(item.target);}
const adapter=lf(await fs.readFile(path.join(source,'presentation-adapter.cjs'),'utf8'));await fs.writeFile(path.join(out,'presentation-adapter.generated.js'),'var ANewPresentation=(()=>{const module={exports:{}};\n'+includeFundamentalText(adapter,'./fundamental-text.cjs')+'\nreturn module.exports;})();\n');names.push('presentation-adapter.generated.js');
let worker='// Built from shared code only; no prices, dates, credentials or datasets.\n';for(const [file,name]of [['finite-engine.cjs','AFiniteEngine'],['dataset-runtime.cjs','AFiniteDataset']]){const code=lf(await fs.readFile(path.join(source,'engine',file),'utf8'));worker+=`(()=>{const module={exports:{}};const require=n=>{if(n==='./finite-engine.cjs')return globalThis.AFiniteEngine;throw Error('module_not_allowed');};\n${code}\nglobalThis.${name}=module.exports;})();\n`;}worker+=lf(await fs.readFile(path.join(source,'engine/worker-entry.js'),'utf8'));await fs.writeFile(path.join(out,'new-a-finite-worker.generated.js'),worker);names.push('new-a-finite-worker.generated.js');
const compatibility=[];for(const i of contract.compatibilityAssets){await fs.writeFile(path.join(gate,'public',i.target),assetBytes(await fs.readFile(path.join(baseline,i.source)),i));compatibility.push('/'+i.target);}names.sort();await fs.writeFile(path.join(gate,'src/research-a/assets.generated.ts'),'// Build-only source allowlist; no data.\nexport const ASSET_NAMES: string[]='+JSON.stringify(names)+';\nexport const COMPAT_ASSET_NAMES: string[]='+JSON.stringify(compatibility)+';\n');
console.log(JSON.stringify({dataFreeFrame:true,assets:names.length,privateDataRead:false}));
