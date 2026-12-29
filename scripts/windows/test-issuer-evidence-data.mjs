import assert from 'node:assert/strict';
import { test } from 'node:test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { resolveIssuerDateEvidence, loadIssuerDateEvidence } from './cloud-premium-references/issuer-date-evidence.mjs';

const sha = value => createHash('sha256').update(value).digest('hex');
const instant = '2026-12-28T08:58:44.710Z', now = () => Date.parse(instant) + 3600000;
function setup(t) {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'issuer-review-'));
  t.after(() => fs.rmSync(home, {recursive:true, force:true}));
  const dir = name => { const p = path.join(home, name); fs.mkdirSync(p); return p; };
  const privateWorkspace = dir('workspace'), outputDirectory = dir('host');
  const pin = (name, value) => {
    const file = path.join(outputDirectory, name);
    const bytes = typeof value === 'string' ? value : JSON.stringify(value);
    fs.writeFileSync(file, bytes);
    return {path:file,sha256:sha(bytes)};
  };
  const state = {claims:{}, posted:{}}, originals = new Map(), reports = [], reads = new Map();
  const packet = { schema:'CLOUD_OFFICIAL_DISCLOSURE_DATA_V1', claimId:sha('owned'), records:[] };
  function add(code, kind='pdf') {
    const symbolName = 'テスト発行元' + code, host = 'https://issuer' + code + '.example.org';
    const alertId = 'alert-'+code, title = '月次売上高のお知らせ（11月度）', prior = kind === 'prior', clocked = kind === 'clock';
    const html = kind === 'html', xml = kind === 'xml';
    const row = { alertId, symbolCode:code, symbolName, analysisCutoff:instant,
      kind:html?'html':'pdf', title, url:host + (html?'/post/item':'/ir/nov.pdf'), pages:prior?2:1,
      listing:host+'/ir/', profile:host+'/about/', formalName:'株式会社'+symbolName };
    const day = '2026-12-10';
    if (!prior) row.publishedAt = clocked ? day+'T16:30:00+09:00' : day;
    const use = (key, body) => { originals.set(key==='document'?row.url:row[key],body);row[key+'Sha256']=sha(body); };
    use('profile','<table><tr><th>社名</th><td>'+row.formalName+'</td></tr></table>');
    if (xml) {
      row.feed = host+'/news.xml';
      use('feed','<news><item><date>'+day+'</date><title><![CDATA['+title+']]></title><link>'+row.url+'</link></item></news>');
    } else {
      const time = prior ? '' : '<time datetime="'+row.publishedAt+'">'+day+(clocked?' 16:30 JST':'')+'</time>';
      row.row = '<div class="new">'+ time +'<a href="'+row.url+'">'+title+'<span>(139KB)</span></a></div>';
    }
    use('listing','<a href="/about/">会社概要</a>'+(xml?'<a href="/news.xml">XML</a>':row.row));
    use('document',html?'<main><h1>'+title+'</h1><time>'+day+'</time><p>実際の発行会社が掲載した月次の資料です。個別の売上高を開示します。</p></main>':'%PDF-1.7\n'+code);
    const identity = {alertId, symbolName,symbolCode:code,analysisCutoff:instant};
    const item = { title, url:row.url, contentReviewed:true, contentSha256:row.documentSha256,
      reviewedPageCount:row.pages, totalPageCount:row.pages, publicationSourceUrl:row.feed || row.listing,
      issuerIdentityProfile:{url:row.profile, formalName:row.formalName} };
    let label = day+' '+title+(clocked?'(16:30 JST)':'(時刻記載なし)');
    if (prior) {
      const a='2026年12月10日\n2026年11月度実績', b='全店 109％\n既存店 101％';
      const id='extract_'+'a'.repeat(32), acquiredUtcDay='2026-12-25';
      const capture=pin(code+'-prior.json',{extract_id:id,result:{url:row.url,acquired_at:acquiredUtcDay+'T00:00:00Z',
        publish_date:'2026-12-01',full_content:a+'\n'+b}});
      const extraction=pin(code+'-text.txt','PAGE 1\n'+a+'\nPAGE 2\n'+b+'\n');
      row.prior={documentDate:day,periodText:'2026年11月度',extractId:id,acquiredUtcDay,capture,extraction};
      item.documentDate=day; item.publicationDateKnown=false;item.publicationTimeKnown=false;
      item.verifiedVisibleBy={format:'issuer-reviewed-public-by-v2',acquiredUtcDay,latestDayJst:'2026-12-26',
        exclusiveUpperBoundUtc:'2026-12-26T00:00:00.000Z',materialSha256:sha((a+b).replace(/\s/g,'')),
        captureSha256:capture.sha256,historicalPdfSha256:null};
      label=day+'付 '+title+'〔2026-12-26までに公開確認・掲載日不明〕(時刻記載なし)';
    } else {
      item.publishedAt=row.publishedAt;
      if (!clocked) item.publishedAtPrecision='date_only';
      if (html) item.contentFormat='html';
    }
    state.claims[alertId]={...identity,claimId:packet.claimId};
    const report = {...identity,disclosures:[item],fields:[{name:'開示リンク',value:'['+label+']('+row.url+')'}],
      sourceChecks:[{role:'official_ir',url:row.listing,checked:true,checkedUrls:[row.listing,row.profile,row.url,...(xml?[row.feed]:[])]}]};
    reports.push(report);packet.records.push(row);
    return {row,report,item,label,use};
  }
  const fetchImpl = async (url,req) => {
    assert.equal(req.method,'GET'); assert.equal(req.redirect,'error');
    reads.set(url,1+(reads.get(url)||0));
    return new Response(originals.get(url),{status:originals.has(url)?200:404});
  };
  const scope = {reports,state,privateWorkspace,outputDirectory,now,fetchImpl};
  const run = (override={}) => resolveIssuerDateEvidence({...scope,reviewedIssuerRecords:pin('review.json',packet),...override});
  return {add,packet,scope,run,originals,reads,pin};
}

test('new issuers, layouts, a clock, linked XML, HTML and two-page public capture use one unchanged resolver',async t=>{
  const b=setup(t), items=['pdf','html','xml','clock','prior'].map((kind,i)=>b.add(String(1700+i),kind));
  const proof=await b.run().catch(e=>{throw Error(JSON.stringify(e.repairTargets||e.message))});
  const {report,row,label}=items[1];
  assert.equal(proof.allowsDetail(report,label,row.url),false);
  const options={...b.scope,file:proof.path,sha256:proof.sha256};
  assert.throws(()=>loadIssuerDateEvidence(options),/HTML-only/);
  const observations=await proof.reverify({fetchImpl:b.scope.fetchImpl});
  assert.equal(observations.length,5);
  for (const {report,row,label} of items) assert.equal(proof.allows(report,label,row.url),true);
  assert.equal(proof.allowsDetail(report,label,row.url),true);
  assert.equal(proof.allowsDetail(items[0].report,items[0].label,items[0].row.url),false);
  const timing=observations[4].publication;
  assert.equal(timing.publicationDateKnown,false);
  assert.equal(timing.historicalPdfSha256,null);
  assert.equal(timing.publicationAt,undefined);
  assert.deepEqual(timing.verifiedVisibleBy,items[4].item.verifiedVisibleBy);
  assert.equal(observations[3].publication.publicationAt,items[3].row.publishedAt);
  assert.ok([...b.reads.values()].every(n=>n===2));
  b.originals.set(row.url,'changed');
  await assert.rejects(proof.reverify({fetchImpl:b.scope.fetchImpl}),e=>e.repairTargets.length===1&&e.repairTargets[0].alertId===report.alertId);
  assert.equal(proof.allows(report,label,row.url),false);
  const file=items[4].row.prior.capture.path;
  fs.appendFileSync(file,' ');
  assert.throws(()=>proof.assertUnchanged(),/changed/);
});

for(const [reason,kind,alter] of [
  ['wrong company','pdf',({row})=>{row.symbolName='他社';}],
  ['changed claim','pdf',({b})=>{b.packet.claimId=sha('other');}],
  ['different analysis instant','prior',({row})=>{row.analysisCutoff='2026-12-29T00:00:00Z';}],
  ['wrong issuer profile','html',({use})=>use('profile','<tr><th>社名</th><td>株式会社他社</td></tr>')],
  ['cross origin','pdf',({row})=>{row.profile='https://other.example.org/about/';}],
  ['hidden clock','pdf',({row,use,b})=>{const s=b.originals.get(row.listing);row.row=row.row.replace('</time>',' 16:15</time>');use('listing',s.replace('</time>',' 16:15</time>'));}],
  ['document title','pdf',({row})=>{row.title='発表';}],
  ['duplicate entry','xml',({use,b,row})=>use('feed',b.originals.get(row.feed).repeat(2))],
  ['unlinked feed','xml',({use})=>use('listing','<a href="/about/">会社概要</a>')],
  ['missing article body','html',({use,row})=>use('document','<main><h1>'+row.title+'</h1><time>2026-12-10</time></main>')],
  ['stale PDF hash','pdf',({b,row})=>b.originals.set(row.url,'%PDF-other')],
  ['missing page','prior',({row})=>{row.pages=1;}],
  ['partial archived table','prior',({row,b})=>{const p=row.prior;
    const old=JSON.parse(fs.readFileSync(p.capture.path)); old.result.full_content=old.result.full_content.split('全店')[0];p.capture=b.pin('partial',old);}],
  ['incomplete current extraction','prior',({row,b})=>{row.prior.extraction=b.pin('one-page','PAGE 1\n2026年12月10日 2026年11月度実績');}],
  ['converting prior observation to a publication time','prior',({item})=>{item.publishedAt='2026-12-10';}],
  ['dated listing replaced by capture','prior',({b,row,use})=>{row.row=row.row.replace('<a ','2026年12月10日<a ');use('listing','<a href="/about/">会社概要</a>'+row.row);}],
  ['other filing period','prior',({row})=>{row.prior.periodText='2026年10月度';}],
  ['same day JST publication','pdf',({b,row,item,report,use})=>{const set=s=>s.replaceAll('2026-12-10','2026-12-28');
    report.fields[0].value=set(report.fields[0].value);row.publishedAt=item.publishedAt='2026-12-28';row.row=set(row.row);use('listing',set(b.originals.get(row.listing)));}],
  ['duplicated record','html',({b,row})=>b.packet.records.push({...row})],
  ['clock changed','clock',({item})=>{item.publishedAt='2026-12-10T15:30:00+09:00';}],
]) test('reject reviewed data with '+reason, async t=>{
  const b=setup(t);alter({...b.add('1777',kind),b});
  await assert.rejects(b.run(),e=>!!(e.repairTargets?.[0].issues[0].message||/claim|duplicate/.test(e.message)));
});

test('untrusted report metadata, changed SHA and a packet inside the report directory confer no admission',async t=>{
  const b=setup(t), {report}=b.add('1801','prior');
  const pin=b.pin('unique.json',b.packet);
  report.reviewedIssuerRecords=pin;
  await assert.rejects(b.run({reviewedIssuerRecords:null}));
  await assert.rejects(b.run({reviewedIssuerRecords:{...pin,sha256:'a'.repeat(64)}}),/host pin/);
  const file=path.join(b.scope.privateWorkspace,'local.json'); fs.copyFileSync(pin.path,file);
  await assert.rejects(b.run({reviewedIssuerRecords:{...pin,path:file}}),/outside/);
  assert.equal(b.reads.size,0);
});


test('reviewed XML can be directly syndicated or selected by an exact, inert same-site loader',async t=>{
  for (const mode of ['link','loader']) {
    const b=setup(t), {row,use,report}=b.add('1750','xml');
    use('profile','<tr><th>商号</th><td>'+row.formalName+'</td></tr>');
    const profile='<a href="/about/">会社概要</a>';
    if (mode==='link') use('listing',profile+'<link href="/news.xml" rel="alternate" type="application/rss+xml">');
    else {
      row.loader=new URL('/news.js',row.listing).href;
      report.sourceChecks[0].checkedUrls.push(row.loader);
      use('listing',profile+'<script src="/news.js"></script>');
      use('loader','throw Error("never run me"); load({url:"/news.xml?" + Math.random(),dataType:"xml"});');
    }
    const result=await b.run();
    assert.equal((await result.reverify({fetchImpl:b.scope.fetchImpl})).length,1);
    if(mode==='loader') {
      for (const script of ['load({url:"/unrelated.xml",dataType:"xml"});','/* load({url:"/news.xml",dataType:"xml"}); */',
        'load({url:"/news.xml"+suffix,dataType:"xml"});','load({url:"/news.xml",url:"/other.xml",dataType:"xml"});']) {
        use('loader',script);
        await assert.rejects(b.run(),e=>e.repairTargets?.[0].issues[0].message.includes('literal XML reference'));
      }
    }
  }
});
test('the complete selected row can contain nested layout elements but not hide an outer publication date',async t=>{
  const b=setup(t),{row,use}=b.add('1779','prior');
  row.row='<div>'+row.row+'</div>';
  const profile='<a href="/about/">会社概要</a>';
  use('listing',profile+row.row);
  const proof=await b.run();
  assert.equal((await proof.reverify({fetchImpl:b.scope.fetchImpl})).length,1);
  use('listing',profile+'<li>2026年12月10日'+row.row+'</li>');
  await assert.rejects(b.run(),e=>e.repairTargets?.[0].issues[0].message.includes('nested fragment'));
  row.row=row.row.match(/<a\b[^>]*>[\s\S]*?<\/a>/i)[0];
  await assert.rejects(b.run(),e=>e.repairTargets?.[0].issues[0].message.includes('whole issuer row'));
});
test('duplicate fields and unrecognised authority keys in a review are rejected before fetching',async t=>{
  const b=setup(t),{row}=b.add('1751');
  const text=JSON.stringify(b.packet).replace('{"schema":','{"schema":"other","schema":');
  await assert.rejects(b.run({reviewedIssuerRecords:b.pin('repeat.json',text)}),/duplicate/);
  row.verified=true;
  await assert.rejects(b.run(),/unexpected or incomplete/);
  assert.equal(b.reads.size,0);
});
