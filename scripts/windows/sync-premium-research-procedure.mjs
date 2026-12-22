import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const guide='FUNDAMENTAL_RESEARCH_PROCEDURE.md';
const sourcePath='premium_worker/'+guide;
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');

export function syncResearchProcedure(sourceRepo,{check=false,cloudRepo=path.resolve(import.meta.dirname,'../..')}={}) {
  const git=(...args)=>execFileSync('git',['--no-optional-locks',...args],{
    cwd:sourceRepo,windowsHide:true,maxBuffer:4*1024*1024,
  });
  const commit=git('rev-parse','HEAD').toString().trim();
  const branch=git('branch','--show-current').toString().trim();
  const original=git('show',`${commit}:${sourcePath}`);
  const working=fs.readFileSync(path.join(sourceRepo,sourcePath));
  // Git normalizes text line endings. Refuse uncommitted content changes.
  if(original.toString('utf8').replace(/\r\n/g,'\n')!==working.toString('utf8').replace(/\r\n/g,'\n')) {
    throw new Error('Commit the canonical Premium procedure before syncing');
  }
  const base=path.join(cloudRepo,'scripts/windows/cloud-premium-references');
  const manifestFile=path.join(base,'COPY_MANIFEST.json');
  const manifest=JSON.parse(fs.readFileSync(manifestFile,'utf8'));
  const fingerprint=hash(original);
  const receipt={schema:'PREMIUM_CLOUD_RESEARCH_PROCEDURE_V1',source_repository:'Ken5InvestmentLab/weekly_report_gas',
    source_path:sourcePath,source_commit:commit,source_branch:branch,sha256:fingerprint};
  const previous=manifest.shared_research_procedure;
  const copied=path.join(base,guide);
  const stage=path.join(cloudRepo,'scripts/windows/new-a-fundamental-stage.mjs');
  const code=fs.readFileSync(stage,'utf8');
  const guidePin=new RegExp(`('${guide.replaceAll('.','\\.')}': ')[a-f0-9]{64}(')`);
  const manifestPin=/('COPY_MANIFEST\.json': ')[a-f0-9]{64}(')/;
  if(check) {
    if(!previous||previous.sha256!==fingerprint||!fs.existsSync(copied)||hash(fs.readFileSync(copied))!==fingerprint
      ||manifest.files[guide]?.sha256!==fingerprint||!code.includes(`'${guide}': '${fingerprint}'`)
      ||!code.includes(`'COPY_MANIFEST.json': '${hash(fs.readFileSync(manifestFile))}'`)) {
      throw new Error('Premium/Cloud research procedure differs; run the sync command and focused checks');
    }
    // Later unrelated Premium commits do not invalidate an unchanged procedure.
    console.log('Shared research procedure matches Premium and Cloud',fingerprint);
    return previous;
  }
  manifest.shared_research_procedure=receipt;
  manifest.files[guide]={source_path:sourcePath,sha256:fingerprint};
  const manifestBytes=Buffer.from(JSON.stringify(manifest,null,2)+'\n');
  let updated=guidePin.test(code)?code.replace(guidePin,(_,prefix,suffix)=>prefix+fingerprint+suffix)
    :code.replace('const REFERENCE_FILES = {',`const REFERENCE_FILES = {\n  '${guide}': '${fingerprint}',`);
  if(!manifestPin.test(updated))throw new Error('Cloud reference manifest pin is missing');
  updated=updated.replace(manifestPin,(_,prefix,suffix)=>prefix+hash(manifestBytes)+suffix);
  fs.writeFileSync(copied,original);
  fs.writeFileSync(manifestFile,manifestBytes);
  fs.writeFileSync(stage,updated);
  console.log('Synced committed Premium research procedure',commit,fingerprint);
  return receipt;
}

if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  const source=process.argv[2]||process.env.CLOUD_PREMIUM_REVIEW_REPO;
  if(!source)throw new Error('Usage: node scripts/windows/sync-premium-research-procedure.mjs <Premium repository> [--check]');
  syncResearchProcedure(path.resolve(source),{check:process.argv.includes('--check')});
}
