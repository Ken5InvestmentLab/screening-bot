import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {verifyIssuerXmlChain, individualIssuerXmlPublication, resolveIssuerDateEvidence} from './cloud-premium-references/issuer-date-evidence.mjs';
import {prepareReportBatch} from './cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs';
const sourceUrl='https://www.nissan-shatai.co.jp/NEWS/XML/news.xml';
const issuerUrl='https://www.nissan-shatai.co.jp/NEWS/index.html';
const loaderUrl='https://www.nissan-shatai.co.jp/SHARED/JS/news.js';
const url='https://www.nissan-shatai.co.jp/NEWS/PDF/20261112_news.pdf';
const title='既存車両を活かす脱炭素';
const html='<meta name="description" content="日産車体株式会社のニュースページです。"><meta name="keywords" content="日産車体株式会社,日産車体,ニュース"><script src="/SHARED/JS/news.js"></script>';
const loader='$.ajax({url: "/NEWS/XML/news.xml?"+Math.random(), dataType: "xml"});';
const row='<article><area>NEWS</area><date>2026年11月12日</date><description><![CDATA['+title+']]></description><path>/NEWS/PDF/20261112_news.pdf</path></article>';
const xml='<NEWS>'+row+'</NEWS>';
const record={format:'issuer-xml-article-v1',tag:'article',publicationField:{tag:'date'},title,listedUrl:url};
const chain={issuerHtml:html,issuerUrl,loaderBody:loader,loaderUrl,sourceUrl,symbolCode:'7222',symbolName:'日産車体'};
const hash=b=>createHash('sha256').update(b).digest('hex');

test('United exact incident original is direct while sibling and general pages remain rejected',async()=>{
  const original='https://united.jp/news/info/post_170.html';
  for(const target of [original,'https://united.jp/news/info/post_171.html','https://united.jp/news/info/']) {
    const r={alertId:'owned',symbolCode:'2497',symbolName:'ユナイテッド',fields:[{name:'開示リンク',
      value:`[2026-11-21 不正アクセスのお知らせ(14:05)](${target})`}]};
    try { await prepareReportBatch([r],{posted:{},claims:{owned:{claimId:'owned',symbolCode:'2497',symbolName:'ユナイテッド'}}},{localOnly:true}); }
    catch(error) {
      const direct=error.repairTargets?.flatMap(t=>t.issues).filter(i=>i.rule==='assertDisclosureLinksAreDirectDisclosures')||[];
      assert.equal(direct.length,target===original?0:1);
    }
  }
});

test('exact owned HTML and literal loader prove the XML source without code execution',()=>{
  assert(verifyIssuerXmlChain(chain));
  const bad=[{symbolCode:'7201'},{symbolName:'日産車体九州'},{sourceUrl:sourceUrl+'?x=1'},
    {issuerHtml:html.replace('株式会社のニュース','九州株式会社のニュース')},
    {issuerHtml:html+'<script src="/SHARED/JS/news.js"></script>'},
    {issuerHtml:'<!--'+html+'-->'},{loaderBody:loader.replace('news.xml','other.xml')},
    {loaderBody:loader+loader},{loaderUrl:'https://other.example/news.js'}];
  for(const changes of bad)assert.throws(()=>verifyIssuerXmlChain({...chain,...changes}));
});
test('exact XML article binds title, original path and real date-only day',()=>{
  assert.equal(individualIssuerXmlPublication(xml,sourceUrl,record).publicationDate,'2026-11-12');
  const bad=[xml.replace(title,'other'),'<NEWS>'+row+row+'</NEWS>',xml.replace('11月12日','11月12日10:00'),
    xml.replace('</date>','</date><date>2026年11月13日</date>'),xml.replace('20261112_news.pdf','other.pdf'),
    xml.replace('<area>NEWS','<area>IR'),xml.replace('<NEWS>','<!DOCTYPE NEWS><NEWS>')];
  for(const changed of bad)assert.throws(()=>individualIssuerXmlPublication(changed,sourceUrl,record));
  assert.throws(()=>individualIssuerXmlPublication(xml,sourceUrl,{...record,listedUrl:'https://other.example/NEWS/PDF/20261112_news.pdf'}));
});
test('resolver pins and freshly rechecks the owned XML chain and all original bytes',async t=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'issuer-xml-'));t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const workspace=path.join(root,'private');fs.mkdirSync(workspace);
  const pdf=Buffer.from('%PDF-synthetic-three-pages');
  const label='2026-11-12 '+title+'(時刻記載なし)';
  const report={alertId:'owned',symbolCode:'7222',symbolName:'日産車体',analysisCutoff:'2026-12-25T09:04:47.170Z',
    fields:[{name:'開示リンク',value:`[${label}](${url})`}],disclosures:[{url,title,
      publicationSourceUrl:sourceUrl,publicationIssuerUrl:issuerUrl,publicationRecord:record,
      publishedAt:'2026-11-12',publishedAtPrecision:'date_only',contentReviewed:true,contentSha256:hash(pdf),
      reviewedPageCount:3,totalPageCount:3}]};
  const state={posted:{},claims:{owned:{claimId:'immutable-owner',symbolCode:'7222',symbolName:'日産車体',analysisCutoff:report.analysisCutoff}}};
  const bodies=new Map([[sourceUrl,xml],[issuerUrl,html],[loaderUrl,loader],[url,pdf]]);
  const fetchImpl=async(input,opts)=>{assert.equal(opts.method,'GET');assert(bodies.has(input));return new Response(bodies.get(input),{status:200});};
  const proof=await resolveIssuerDateEvidence({reports:[report],state,privateWorkspace:workspace,
    outputDirectory:path.join(root,'proof'),fetchImpl,now:()=>Date.parse('2026-12-25T10:00:00Z')});
  assert(proof.allows(report,label,url));await proof.reverify({fetchImpl});assert(proof.allows(report,label,url));
  for (const change of [r=>r.disclosures[0].title='別タイトル',
    r=>r.fields[0].value=r.fields[0].value.replace(title,'別タイトル')]) {
    const bad=structuredClone(report);change(bad);
    await assert.rejects(resolveIssuerDateEvidence({reports:[bad],state,privateWorkspace:workspace,
      outputDirectory:path.join(root,'proof'),fetchImpl,now:()=>Date.parse('2026-12-25T10:00:00Z')}),
      error=>error.repairTargets?.some(target=>target.issues.some(issue=>/title and displayed label/.test(issue.message))));
  }

  bodies.set(sourceUrl,xml.replace('2026年11月12日','2026年11月13日'));
  await assert.rejects(proof.reverify({fetchImpl}),/fresh/i);
});
