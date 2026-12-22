import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import test from 'node:test';
import {syncResearchProcedure} from './sync-premium-research-procedure.mjs';

function fixture(t){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'cloud-research-sync-'));
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
 const source=path.join(root,'source'),cloud=path.join(root,'cloud');
 const base=path.join(cloud,'scripts/windows/cloud-premium-references');
 fs.mkdirSync(path.join(source,'premium_worker'),{recursive:true});fs.mkdirSync(base,{recursive:true});
 const git=(...args)=>execFileSync('git',args,{cwd:source,windowsHide:true,stdio:'pipe'});
 git('init');git('config','user.email','fixture@example.invalid');git('config','user.name','Fixture');
 const original=path.join(source,'premium_worker/FUNDAMENTAL_RESEARCH_PROCEDURE.md');
 fs.writeFileSync(original,'# Common procedure\nRead the original documents.\n');
 git('add','.');git('commit','-m','Initial procedure');
 fs.writeFileSync(path.join(base,'COPY_MANIFEST.json'),JSON.stringify({files:{},historical_runtime:'retained'}));
 const stage=path.join(cloud,'scripts/windows/new-a-fundamental-stage.mjs');
 fs.writeFileSync(stage,`const REFERENCE_FILES = {\n  'COPY_MANIFEST.json': '${'0'.repeat(64)}',\n};\n`);
 return {source,cloud,base,stage,original,git};
}

test('sync pins exact committed guide and detects copy/pin drift without adopting runtime files',t=>{
 const f=fixture(t);
 syncResearchProcedure(f.source,{cloudRepo:f.cloud});
 syncResearchProcedure(f.source,{cloudRepo:f.cloud,check:true});
 const manifest=JSON.parse(fs.readFileSync(path.join(f.base,'COPY_MANIFEST.json')));
 assert.equal(manifest.historical_runtime,'retained');
 assert.deepEqual(fs.readFileSync(path.join(f.base,'FUNDAMENTAL_RESEARCH_PROCEDURE.md')),fs.readFileSync(f.original));
 fs.writeFileSync(path.join(f.source,'unrelated.txt'),'unrelated');f.git('add','.');f.git('commit','-m','Other work');
 syncResearchProcedure(f.source,{cloudRepo:f.cloud,check:true});
 fs.appendFileSync(path.join(f.base,'FUNDAMENTAL_RESEARCH_PROCEDURE.md'),'tampered');
 assert.throws(()=>syncResearchProcedure(f.source,{cloudRepo:f.cloud,check:true}),/differs/);
 syncResearchProcedure(f.source,{cloudRepo:f.cloud});
 fs.appendFileSync(f.original,'New research rule\n');f.git('add','.');f.git('commit','-m','Research change');
 assert.throws(()=>syncResearchProcedure(f.source,{cloudRepo:f.cloud,check:true}),/differs/);
 syncResearchProcedure(f.source,{cloudRepo:f.cloud});
 syncResearchProcedure(f.source,{cloudRepo:f.cloud,check:true});
});

test('uncommitted Premium procedure cannot overwrite Cloud reviewed copy',t=>{
 const f=fixture(t);syncResearchProcedure(f.source,{cloudRepo:f.cloud});
 const before=fs.readFileSync(f.stage);
 fs.appendFileSync(f.original,'Unreviewed change\n');
 assert.throws(()=>syncResearchProcedure(f.source,{cloudRepo:f.cloud}),/Commit the canonical/);
 assert.deepEqual(fs.readFileSync(f.stage),before);
});
