// Upload only. Traffic and the existing member policy remain on the predecessor.
import fs from 'node:fs';
import path from 'node:path';
import {execFileSync,spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {preparedBundleHash} from './deploy-with-provider-recovery.mjs';

export function uploadedVersion(output) {
  const text=String(output).replace(/\x1b\[[0-9;]*m/g,'');
  const ids=[...text.matchAll(/Worker Version ID:\s*([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})/g)].map(x=>x[1]);
  return ids.length===1 && !/Current Version ID:|Deployed tentei-kyokuchi-cloud/.test(text)?ids[0]:null;
}

export function releaseChannel(tag) {
  if(/^cloud-deploy-continuity-[A-Za-z0-9._-]{1,80}$/.test(tag))return 'unpublished-upload';
  if(/^cloud-deploy-runner-/.test(tag))throw Error('Update the ordinary release host to continuity before pushing this runner release; predecessor remains live');
  return 'legacy-normal-deploy';
}

async function main() {
  const gate=fileURLToPath(new URL('../',import.meta.url));
  const repo=path.dirname(gate.replace(/[\\/]$/,''));
  const git=args=>execFileSync('git',args,{cwd:repo,encoding:'utf8',windowsHide:true,timeout:30_000}).trim();
  const source=git(['rev-parse','HEAD']);
  const config=JSON.parse(fs.readFileSync(path.join(gate,'wrangler.jsonc'),'utf8'));
  if(process.env.GITHUB_ACTIONS!=='true'||process.env.GITHUB_REPOSITORY!=='Ken5InvestmentLab/screening-bot'
    ||process.env.GITHUB_SHA!==source||process.env.GITHUB_RUN_ATTEMPT!=='1'
    ||process.env.GITHUB_REF!=='refs/tags/cloud-deploy-continuity-'+source.slice(0,12)
    ||config.name!=='tentei-kyokuchi-cloud'||config.keep_vars!==true) throw Error('Exact reviewed upload workflow required');
  const prepared=preparedBundleHash(gate);
  const generated=fs.readFileSync(path.join(gate,'src/operational-build.generated.ts'),'utf8');
  const match=generated.match(/export const operationalBuild = (\{.*\}) as const;/);
  if(!match)throw Error('Exact prepared operational build is unavailable');
  const operationalBuild=JSON.parse(match[1]);
  if(operationalBuild.source_commit!==source)throw Error('Prepared operational source differs');
  if(git(['ls-remote','origin','refs/heads/research/weak-early-beta']).split(/\s+/)[0]!==source)throw Error('Stale source');
  const receipt={identity:'CLOUD_REVIEWED_VERSION_UPLOAD_V1',source_commit:source,preparedBundleSha256:prepared,
    startedAt:new Date().toISOString(),operationalBuild,versions_upload:true,published:false,ok:false};
  const outputPath=path.join(repo,'.cache/weak_early_beta/cloud-deploy-recovery.json');
  fs.mkdirSync(path.dirname(outputPath),{recursive:true});
  const save=()=>fs.writeFileSync(outputPath,JSON.stringify(receipt,null,2)+'\n');
  save();
  const args=['versions','upload','--env=','--minify','--keep-vars','--tag',source];
  let output='';
  const code=await new Promise((resolve,reject)=>{
    const child=spawn(process.execPath,[path.join(gate,'node_modules/wrangler/bin/wrangler.js'),...args],
      {cwd:gate,windowsHide:true,stdio:['ignore','pipe','pipe']});
    for(const [stream,destination] of [[child.stdout,process.stdout],[child.stderr,process.stderr]])stream.on('data',chunk=>{
      output=(output+chunk.toString()).slice(-2_000_000);destination.write(chunk);
    });
    child.once('error',reject);child.once('exit',resolve);
  });
  receipt.versionId=uploadedVersion(output);receipt.finishedAt=new Date().toISOString();
  receipt.ok=code===0&&!!receipt.versionId&&preparedBundleHash(gate)===prepared;
  save();
  if(!receipt.ok)throw Error('Upload incomplete or ambiguous; reconcile provider before retry');
  console.log(JSON.stringify({reviewedVersionUpload:receipt,liveTrafficChanged:false}));
}
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  if(process.argv[2]==='--check-channel') {
    try{console.log(releaseChannel(process.env.GITHUB_REF_NAME||''));}
    catch(error){console.error(error.message);process.exitCode=1;}
  } else main().catch(error=>{console.error(error.message);process.exitCode=1;});
}
