import {test} from 'node:test';
import assert from 'node:assert/strict';
import {uploadedVersion,releaseChannel} from '../weak-early-beta-gate/scripts/prepare-reviewed-version.mjs';
const id='00000000-0000-4000-8000-000000000001';
test('unpublished version upload is distinct from normal 100 percent deployment',()=>{
  assert.equal(uploadedVersion('Worker Version ID: '+id),id);
  for(const text of ['Current Version ID: '+id,'Worker Version ID: '+id+'\nDeployed tentei-kyokuchi-cloud',
    'Worker Version ID: '+id+'\nWorker Version ID: '+id,'Worker Version ID: unknown'])assert.equal(uploadedVersion(text),null);
});
test('a future runner change requires the updated host before any upload or publication',()=>{
  assert.throws(()=>releaseChannel('cloud-deploy-runner-nextcalendar'),/Update the ordinary release host/);
  assert.equal(releaseChannel('cloud-deploy-continuity-nextcalendar'),'unpublished-upload');
  assert.equal(releaseChannel('cloud-deploy-maintenance-reviewed-exception'),'legacy-normal-deploy');
});
