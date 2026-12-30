"""Readonly normal-restoration lineage, never new release or replay authority.

Original UTF8 core receipts/provider bytes and their clocks are retained. The
archived accepted deployment is distinct from the final actual predecessor.
Every consumption reconstructs the dedicated type through the normal verifiers.
"""
from copy import deepcopy
from pathlib import Path
import hashlib,json,re
from . import continuing_acceptance as ca
from . import continuing_transition as transition
from .files import digest
from .release_maintenance import read_restored_release,verify_restored_release
from .operational_admission import ORIGIN

SCHEMA='NEW_A_NORMAL_RESTORATION_CHAIN_V1'
EVIDENCE_SCHEMA='NEW_A_NORMAL_RESTORATION_CHAIN_EVIDENCE_V1'
_SEAL=object()
_HEX=re.compile(r'[a-f0-9]{64}')
IMMUTABLE=('source_commit','version_id','build_input_sha256','activation_sha256','acceptance_sha256',
           'policy_sha256','ci_run_id','tag','target')
DEPLOYMENT=('source_commit','target','deployment_id','version_id','build_input_sha256','policy_sha256','ci_run_id','tag')

def _reference(value):
    ca.require(isinstance(value,dict) and set(value)=={'schema','restorations'} and value['schema']==SCHEMA
        and isinstance(value['restorations'],list) and len(value['restorations'])>=1,
        'explicit complete nonempty normal restoration chain required')
    seen=set()
    for hop in value['restorations']:
        ca.require(isinstance(hop,dict) and set(hop)=={'normal_release','restored_provider'},'exact normal restoration hop references required')
        ref=hop['normal_release'];provider=hop['restored_provider']
        ca.require(isinstance(ref,dict) and set(ref)=={'operation_sha256','released_sha256'}
            and all(isinstance(v,str) and _HEX.fullmatch(v) for v in ref.values())
            and ref['operation_sha256'] not in seen,'unique original normal restoration operations required')
        seen.add(ref['operation_sha256'])
        ca.require(isinstance(provider,dict) and set(provider)=={'path','sha256'}
            and isinstance(provider['path'],str) and Path(provider['path']).is_absolute()
            and isinstance(provider['sha256'],str) and _HEX.fullmatch(provider['sha256']),
            'exact original restored normal provider raw reference required')
    return deepcopy(value)

def _provider_bytes(ref):
    path=Path(ref['path'])
    ca.require(path.is_absolute() and path.resolve(strict=True)==path and path.is_file() and not path.is_symlink()
        and 0<path.stat().st_size<=16_384,'regular immutable normal provider original required')
    raw=path.read_bytes()
    ca.require(hashlib.sha256(raw).hexdigest()==ref['sha256'],'restored normal provider original changed')
    return raw.decode('utf8')

def read_chain(repo,reference):
    reference=_reference(reference)
    hops=[dict(normal_release=read_restored_release(repo,row['normal_release']),
               restored_provider_raw=_provider_bytes(row['restored_provider'])) for row in reference['restorations']]
    # Real re-read of the canonical core4 and bytes, never a cached success flag.
    ca.require(all(read_restored_release(repo,row['normal_release'])==hop['normal_release']
        and _provider_bytes(row['restored_provider'])==hop['restored_provider_raw']
        for row,hop in zip(reference['restorations'],hops)),'normal restoration originals changed during read')
    return dict(schema=EVIDENCE_SCHEMA,reference=reference,hops=hops)

class VerifiedRestorationChain:
    """Dedicated in-process value; audits store evidence, not a reusable boolean."""
    __slots__=('_payload','_checksum','_seal')
    def __init__(self,payload,seal):
        ca.require(seal is _SEAL,'normal restoration chain verifier required')
        self._payload=deepcopy(payload);self._checksum=digest(payload);self._seal=seal
    def _checked(self):
        ca.require(self._seal is _SEAL and digest(self._payload)==self._checksum,'verified restoration chain was changed')
        return deepcopy(self._payload)
    @property
    def evidence(self):return self._checked()['evidence']
    @property
    def historical_pair(self):return self._checked()['historical_pair']
    @property
    def current_pair(self):return self._checked()['current_pair']
    @property
    def provider(self):return self._checked()['provider']
    @property
    def hop_count(self):return len(self._checked()['evidence']['hops'])
    @property
    def evidence_sha256(self):return digest(self.evidence)

def verify_chain(evidence,*,baseline,prior_acceptance,historical_deployment,as_of):
    ca.require(isinstance(evidence,dict) and set(evidence)=={'schema','reference','hops'}
        and evidence['schema']==EVIDENCE_SCHEMA,'typed original normal restoration chain evidence required')
    reference=_reference(evidence['reference'])
    ca.require(isinstance(evidence['hops'],list) and len(evidence['hops'])==len(reference['restorations'])
        and isinstance(historical_deployment,dict),'complete raw restoration chain and archived deployment required')
    first=previous=last_provider=None;last_admitted=None;seen_deployments=set();last_observed=None;repository=None
    for link,hop in zip(reference['restorations'],evidence['hops']):
        ca.require(isinstance(hop,dict) and set(hop)=={'normal_release','restored_provider_raw'}
            and isinstance(hop['normal_release'],dict)
            and hop['normal_release'].get('reference')==link['normal_release'],'normal core4 reference differs')
        old,current,admitted_at=verify_restored_release(hop['normal_release'])
        originals=hop['normal_release']['receipts'];intent=json.loads(originals['intent'])
        ca.require(isinstance(intent.get('repository'),str) and Path(intent['repository']).is_absolute()
            and (repository is None or intent['repository']==repository),
            'all normal restoration operations must belong to the same canonical repository')
        repository=intent['repository']
        raw=hop['restored_provider_raw']
        ca.require(isinstance(raw,str) and 0<len(raw.encode('utf8'))<=16_384
            and hashlib.sha256(raw.encode('utf8')).hexdigest()==link['restored_provider']['sha256'],
            'original restored provider UTF8 bytes differ')
        provider=json.loads(raw)
        transition.checked_normal_deployment(old['source_commit'],old['target'],lambda:deepcopy(provider))
        ca.require(provider.get('synthetic') is not True and provider.get('platform_signature_claimed') is False
            and provider.get('live_traffic_percent')==100 and provider.get('deployment_succeeded') is True
            and provider.get('normal_origin')==ORIGIN
            and all(provider.get(key)==current[key] for key in DEPLOYMENT)
            and provider.get('active_owner_sha256')==historical_deployment['active_owner_sha256'],
            'restored actual normal100 provider differs from the closed core pair')
        deployed_at=ca.timestamp(provider['deployed_at']);observed_at=ca.timestamp(provider['observed_at'])
        # The normal verifier retains admitted < not_after. Normal recovery/close
        # may finish after expiry; these original facts never grant a new mutation.
        ca.require(admitted_at<=deployed_at<=observed_at<=as_of,
            'restoration original clocks are future or reversed')
        if first is None:
            first=old
            ca.require(all(old[key]==historical_deployment[key] for key in DEPLOYMENT)
                and old['activation_sha256']==baseline['activation_sha256']
                and old['acceptance_sha256']==prior_acceptance['sha256']
                and old['source_commit']==baseline['source_commit']
                and ca.timestamp(historical_deployment['deployed_at'])<=admitted_at,
                'restoration root differs from the immutable accepted historical deployment')
            seen_deployments.add(old['deployment_id'])
        else:
            ca.require(old==previous and last_admitted<admitted_at and last_observed<=admitted_at
                and ca.timestamp(last_provider['deployed_at'])<deployed_at,
                'normal restoration hops are omitted/reordered/overlapping or not connected')
        ca.require(all(old[key]==current[key]==first[key] for key in IMMUTABLE)
            and current['deployment_id'] not in seen_deployments,'restoration changed immutable scope or repeated a deployment')
        seen_deployments.add(current['deployment_id'])
        previous=current;last_provider=provider;last_admitted=admitted_at;last_observed=observed_at
    payload=dict(evidence=deepcopy(evidence),baseline=deepcopy(baseline),prior_acceptance=deepcopy(prior_acceptance),
        historical_deployment=deepcopy(historical_deployment),historical_pair=first,current_pair=previous,provider=last_provider)
    return VerifiedRestorationChain(payload,_SEAL)

def checked_chain(value,*,historical_deployment,as_of):
    ca.require(isinstance(value,VerifiedRestorationChain),'new continuity accepts only a verified dedicated restoration chain')
    context=value._checked()
    ca.require(context['historical_deployment']==historical_deployment,'archived historical deployment was replaced with actual predecessor')
    return verify_chain(context['evidence'],baseline=context['baseline'],prior_acceptance=context['prior_acceptance'],
                        historical_deployment=historical_deployment,as_of=as_of)

def reference(evidence):
    ca.require(isinstance(evidence,dict) and evidence.get('schema')==EVIDENCE_SCHEMA,'typed chain evidence required')
    return _reference(evidence['reference'])
