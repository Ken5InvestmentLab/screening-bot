"""Finite, reviewed release overlap; no CLI, network, deployment or scheduler.

The host supplies its normal independent source/CI/provider/primary/native-owner
readers. This is a separate contract; historical effective-OFF proofs stay OFF.
"""
from copy import deepcopy
import json
import re
from . import release_restoration_chain as restoration_chain_contract

from . import continuing_acceptance as ca
from .files import digest

SCHEMA = 'NEW_A_MEMBER_RELEASE_CONTINUITY_V1'
CI_SCHEMA = 'NEW_A_VERSION_UPLOAD_CI_V1'
REVIEW_SCHEMA = 'NEW_A_MEMBER_RELEASE_CONTINUITY_SOURCE_REVIEW_V1'
REVIEW_SCHEMAS = frozenset({REVIEW_SCHEMA,'NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1','NEW_A_MEMBER_NOTIFICATION_CONCURRENT_RELEASE_REVIEW_V1'})
RESTORED_NOTICE_REVIEW_SCHEMA = 'NEW_A_MEMBER_RESTORED_CONTINUITY_AND_NOTIFICATION_REVIEW_V1'
REVIEW_SCHEMAS = REVIEW_SCHEMAS | {RESTORED_NOTICE_REVIEW_SCHEMA}
MAX_WINDOW_MS = 90 * 60_000
ROLLBACK_MARGIN_MS = 5 * 60_000
MAX_OPERATION_MS = 59 * 60_000
BINDINGS = {
    'owner_database_id': 'e0cdb3a7-b682-4db8-96ac-f2afcc9c23cb',
    'member_database_id': 'b2dd18ff-3424-4132-8d38-f10596902d8a',
    'state_database_id': '7f3ee8d9-f935-44c9-b27b-1f4166e27767',
}
HEX = re.compile(r'[a-f0-9]{64}')
COMMIT = re.compile(r'[a-f0-9]{40}')
VERSION = re.compile(r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}')


def _match(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def checked_upload_ci(ci, source):
    ca.require(isinstance(ci, dict) and ci.get('schema') == CI_SCHEMA
        and ci.get('source_commit') == source and _match(COMMIT, source)
        and ci.get('worker') == 'tentei-kyokuchi-cloud'
        and ci.get('workflow') == 'weak-early-beta-report-deploy.yml'
        and ci.get('status') == 'completed' and ci.get('conclusion') == 'success'
        and ci.get('versions_upload') is True and ci.get('standard_wrangler_deploy') is False
        and ci.get('published') is False and ci.get('synthetic') is False
        and type(ci.get('run_id')) is int and ci['run_id'] > 0
        and str(ci.get('tag', '')).startswith('cloud-deploy-continuity-')
        and _match(VERSION, ci.get('version_id')) and _match(HEX, ci.get('build_input_sha256'))
        and _match(HEX, ci.get('raw_log_sha256')), 'exact unpublished version-upload CI required')
    return deepcopy(ci)


def validate_transition(row, *, policy, old, new, marker, review_sha256,
                        approval_sha256, auth_sha256, now_ms):
    ca.require(type(now_ms) is int and type(row.get('starts_at_ms')) is int
        and type(row.get('expires_at_ms')) is int
        and row['starts_at_ms'] <= now_ms < row['expires_at_ms']
        and 0 < row['expires_at_ms'] - row['starts_at_ms'] <= MAX_WINDOW_MS,
        'finite unchanged continuity deadline required')
    ca.require(policy == {'mode':'enabled', 'revision':row['old_policy_revision'],
        'source_commit':row['old_source_commit'], 'worker_version_id':row['old_worker_version_id']}
        and type(policy['revision']) is int and 1 <= policy['revision'] < 2**53,
        'exact enabled predecessor policy required')
    for key, value in BINDINGS.items():
        ca.require(row.get(key) == value, 'continuity database binding differs')
    for prefix, release in (('old', old), ('new', new)):
        ca.require(_match(COMMIT, release.get('source_commit'))
            and _match(VERSION, release.get('version_id')) and _match(HEX, release.get('build_input_sha256'))
            and row.get(prefix+'_source_commit') == release['source_commit']
            and row.get(prefix+'_worker_version_id') == release['version_id']
            and row.get(prefix+'_build_sha256') == release['build_input_sha256'],
            'continuity release differs')
    ca.require(old['source_commit'] != new['source_commit'] and old['version_id'] != new['version_id'],
        'distinct exact releases required')
    kind = row.get('transition_kind')
    ca.require(kind in {'runner_only','reviewed_worker'}
        and (old['build_input_sha256'] == new['build_input_sha256']) == (kind == 'runner_only'),
        'runner-only and changed Worker reviews cannot be interchanged')
    for key, expected in (('approved_review_sha256',review_sha256),
        ('approval_message_sha256',approval_sha256),('unchanged_auth_sha256',auth_sha256)):
        ca.require(_match(HEX, expected) and row.get(key) == expected, 'continuity review or owner original differs')
    ca.require(isinstance(marker,dict) and set(marker) == {'identity','digest'}
        and _match(HEX, marker['digest']) and row.get('projection_identity') == marker['identity']
        and row.get('projection_digest') == marker['digest'], 'continuity member READY generation differs')
    source = json.loads(marker['identity'])
    ca.require(isinstance(source,dict) and set(source) == {'status','dataset_id','revision','as_of','source_version'}
        and source['status'] == 'READY' and type(source['revision']) is int and source['revision'] > 0
        and _match(HEX, source['source_version']), 'verified READY identity required')
    return deepcopy(row)


def prepare(*, old, new, policy, marker, source_review, owner_review, upload_ci,
            unchanged_auth_sha256, starts_at_ms, expires_at_ms, watchdog_reader, now_ms,
            release_hold_not_after_ms, extended_maintenance_intent=None, extended_maintenance_operation=None):
    """Return a plan only after normal independent readers have checked evidence.

    owner_review is the existing verified native owner's new-scope attestation,
    not a boolean grant or an archived work log. It must be read again at arming.
    """
    checked_upload_ci(upload_ci,new['source_commit'])
    # No generic extension: legacy 59m remains unless the same newly approved
    # real maintenance intent explicitly carries the new finite scope.
    max_operation_ms=MAX_OPERATION_MS
    extended=None
    if extended_maintenance_intent is not None or extended_maintenance_operation is not None:
        from .one_time_notification_window import checked_intent
        from datetime import datetime,timezone
        extended=checked_intent(extended_maintenance_intent,operation=extended_maintenance_operation,
            source_review_sha256=digest(source_review),now=datetime.fromtimestamp(now_ms/1000,timezone.utc))
        ca.require(extended['old_source']==old['source_commit'] and extended['candidate_source']==new['source_commit']
            and extended['owner_message_sha256']==owner_review.get('message_sha256')
            and int(ca.timestamp(extended['not_after']).timestamp()*1000)==release_hold_not_after_ms,
            'transition must match exact new original one-time maintenance scope')
        max_operation_ms=extended['minutes']*60_000
    ca.require(type(release_hold_not_after_ms) is int
        and now_ms < expires_at_ms <= release_hold_not_after_ms <= now_ms+max_operation_ms,
        ('transition deadline must fit the existing unextended 59-minute release hold' if extended is None else 'transition deadline must fit the existing unextended reviewed release hold'))
    ca.require(upload_ci['version_id'] == new['version_id']
        and upload_ci['build_input_sha256'] == new['build_input_sha256']
        and source_review.get('schema') in REVIEW_SCHEMAS
        and source_review.get('accepted_owner_source') == old['source_commit']
        and source_review.get('candidate_source') == new['source_commit']
        and source_review.get('unchanged_auth_sha256') == unchanged_auth_sha256,
        'exact new continuity source review required')
    ca.require(owner_review.get('schema') == 'NEW_A_NATIVE_CONTINUITY_REVIEW_V1'
        and owner_review.get('current_owner_verified') is True
        and owner_review.get('same_creator_official_desktop') is True
        and owner_review.get('later_inputs_reviewed') is True and owner_review.get('withdrawn') is False
        and owner_review.get('source_review_sha256') == digest(source_review)
        and _match(HEX,owner_review.get('message_sha256')),
        'fresh verified owner review for this exact new scope required')
    row = dict(singleton=1, transition_kind=source_review['transition_kind'],
        old_policy_revision=policy['revision'],
        **{prefix+'_'+key:release[value] for prefix,release in (('old',old),('new',new))
           for key,value in (('source_commit','source_commit'),('worker_version_id','version_id'),('build_sha256','build_input_sha256'))},
        **BINDINGS, approved_review_sha256=digest(source_review),
        approval_message_sha256=owner_review['message_sha256'], unchanged_auth_sha256=unchanged_auth_sha256,
        starts_at_ms=starts_at_ms, expires_at_ms=expires_at_ms,
        projection_identity=marker['identity'], projection_digest=marker['digest'])
    validate_transition(row,policy=policy,old=old,new=new,marker=marker,review_sha256=digest(source_review),
        approval_sha256=owner_review['message_sha256'],auth_sha256=unchanged_auth_sha256,now_ms=now_ms)
    ca.require(starts_at_ms <= now_ms <= starts_at_ms + 60_000 and callable(watchdog_reader),
        'arm only at the final cutover boundary with a live watchdog')
    plan = dict(schema=SCHEMA,row=row,old=deepcopy(old),new=deepcopy(new),policy=deepcopy(policy),
        marker=deepcopy(marker),source_review=deepcopy(source_review),owner_review=deepcopy(owner_review),
        upload_ci=deepcopy(upload_ci),release_hold_not_after_ms=release_hold_not_after_ms,
        rollback_at_ms=expires_at_ms-ROLLBACK_MARGIN_MS)
    if extended is not None:
        plan.update(extended_maintenance_operation=extended_maintenance_operation,
                    extended_window_sha256=digest(extended))
    ca.require(plan['rollback_at_ms'] > now_ms
        and watchdog_reader(digest(plan),plan['rollback_at_ms']) is True,
        'exact deadline watchdog must be armed before provider cutover')
    return plan


def checked_continuous_handover(proof, database_id, deployment, handover, *, now_ms, live, source_review,
                               restoration_chain=None, as_of=None):
    prior, incumbent = handover
    actual_predecessor_id = prior['deployment_id']
    if source_review.get('schema') == RESTORED_NOTICE_REVIEW_SCHEMA:
        ca.require(as_of is not None, 'normal restoration chain verification clock required')
        chain = restoration_chain_contract.checked_chain(restoration_chain, historical_deployment=prior, as_of=as_of)
        ca.require(proof.get('restoration_chain_sha256') == chain.evidence_sha256
            and ca.timestamp(chain.provider['observed_at']) <= ca.timestamp(incumbent['observed_at'])
            <= ca.timestamp(deployment['deployed_at']),
            'actual incumbent must follow the full normal restoration chain before the new deployment')
        actual_predecessor_id = chain.current_pair['deployment_id']
    else:
        ca.require(restoration_chain is None, 'legacy continuity cannot consume a normal restoration chain')
    ca.require(proof.get('schema') == SCHEMA and proof.get('database_id') == database_id == BINDINGS['member_database_id']
        and proof.get('primary') is True and proof.get('synthetic') is False
        and proof.get('platform_signature_claimed') is False
        and _match(HEX,proof.get('raw_receipt_sha256')) and proof.get('watchdog_armed') is True,
        'independent primary continuity and watchdog proof required')
    ca.require(isinstance(source_review,dict) and source_review.get('schema') in REVIEW_SCHEMAS
        and source_review.get('accepted_owner_source') == prior['source_commit']
        and source_review.get('candidate_source') == deployment['source_commit']
        and proof.get('source_review_sha256') == digest(source_review)
        and proof.get('unchanged_auth_sha256') == source_review.get('unchanged_auth_sha256'),
        'continuity approval must bind the independently regenerated source review')
    ca.require(incumbent.get('schema') == 'NEW_A_HOST_MEMBER_POLICY_INCUMBENT_V1'
        and incumbent.get('database_id') == database_id and incumbent.get('primary') is True
        and incumbent.get('synthetic') is False and incumbent.get('platform_signature_claimed') is False
        and incumbent.get('source_commit') == prior['source_commit']
        and incumbent.get('worker_version_id') == prior['version_id']
        and incumbent.get('deployment_id') == actual_predecessor_id
        and _match(HEX,incumbent.get('raw_receipt_sha256')),
        'actual enabled predecessor primary receipt required')
    row = proof['transition']
    policy = incumbent['policy']
    validate_transition(row,policy=policy,old=prior,new=deployment,marker=proof['marker'],
        review_sha256=proof['source_review_sha256'],approval_sha256=proof['owner_message_sha256'],
        auth_sha256=proof['unchanged_auth_sha256'],now_ms=now_ms if live else proof['observed_at_ms'])
    ca.require(proof.get('policy') == policy and proof.get('old_worker_verified') is True
        and proof.get('new_worker_verified') is True and proof.get('unchanged_authorization') is True
        and proof.get('notifications_sent') == 0,
        'both exact Worker contracts and unchanged access required')
    return deepcopy(policy)


def watchdog_step(plan, *, observed, now_ms, restore_predecessor, read_provider, reserve_rollback,
                  read_runtime):
    """One bounded step for the existing release owner, never a new scheduler.

    An unknown restore result must be reconciled by read_provider before retry.
    The caller records the attempt immutably BEFORE invoking restore_predecessor.
    """
    ca.require(observed['marker'] == plan['marker'], 'member generation changed during release')
    old, new, policy = plan['old'], plan['new'], observed['policy']
    if policy['mode'] == 'enabled' and policy['source_commit'] == new['source_commit'] \
            and policy['worker_version_id'] == new['version_id'] \
            and policy['revision'] == plan['policy']['revision'] + 1:
        provider=read_provider();runtime=read_runtime()
        ca.require(provider['version_id']==new['version_id'] and provider['live_traffic_percent']==100
            and runtime['source_commit']==new['source_commit'] and runtime['activation_verified'] is True
            and runtime['remote_source_commit']==new['source_commit'],
            'final policy alone does not establish the accepted live runtime')
        return 'finalized'
    ca.require(policy == plan['policy'], 'concurrent OFF/canary/policy change; do not override')
    if now_ms < plan['rollback_at_ms']:
        return 'monitor'
    ca.require(observed['version_id'] in {old['version_id'],new['version_id']},
        'unknown provider version; preserve evidence')
    actual = read_provider()
    ca.require(actual['version_id'] in {old['version_id'],new['version_id']}
        and actual['live_traffic_percent'] == 100,'actual provider state must be reconciled before rollback')
    runtime=read_runtime()
    ca.require(runtime['source_commit'] in {old['source_commit'],new['source_commit']}
        and runtime['activation_verified'] is True,'reconcile the accepted canonical runtime before rollback')
    if actual['version_id'] != old['version_id'] or runtime['source_commit'] != old['source_commit']:
        ca.require(callable(reserve_rollback) and reserve_rollback(digest(plan)) is True,
            'rollback already attempted; reconcile the original outcome without retry')
        restore_predecessor(deepcopy(old))
    actual = read_provider()
    ca.require(actual['version_id'] == old['version_id'] and actual['live_traffic_percent'] == 100,
        'rollback unconfirmed; reconcile actual provider before any retry')
    restored=read_runtime()
    ca.require(restored['source_commit']==old['source_commit'] and restored['activation_verified'] is True
        and restored['activation_sha256']==old['activation_sha256']
        and restored['remote_source_commit']==old['source_commit'],
        'rollback must restore the exact source and activation as well as provider traffic')
    return 'rolled_back'


def arm_transition(plan, *, member_db, fresh_reader, owner_is_current, reserve_arm, now_ms):
    """The reviewed host may arm once; this never changes traffic or policy.

    Invoke only under its existing release lease and write-ahead audit. There is
    no file-based proof loader or public HTTP endpoint for issuing this row.
    """
    ca.require(callable(owner_is_current) and owner_is_current() is True,
        'existing exclusive release owner required')
    actual=fresh_reader()
    ca.require(actual['source_review'] == plan['source_review'] and actual['owner_review'] == plan['owner_review']
        and actual['upload_ci'] == plan['upload_ci'] and actual['watchdog_armed'] is True
        and actual['provider_version_id'] == plan['old']['version_id'] and actual['live_traffic_percent'] == 100,
        'fresh exact review, unchanged predecessor traffic and live watchdog required')
    row=validate_transition(plan['row'],policy=actual['policy'],old=plan['old'],new=plan['new'],marker=actual['marker'],
        review_sha256=digest(actual['source_review']),approval_sha256=actual['owner_review']['message_sha256'],
        auth_sha256=actual['source_review']['unchanged_auth_sha256'],now_ms=now_ms)
    ca.require(now_ms < plan['rollback_at_ms'] and reserve_arm(digest(plan)) is True,
        'arming already attempted; reconcile the original row without another write')
    keys=tuple(row)
    sql=('INSERT INTO new_a_member_runner_transition ('+','.join(keys)+') SELECT '+','.join('?' for _ in keys)
        +' FROM new_a_member_release_policy p JOIN private_projection_ready r ON r.singleton=1'
        +" WHERE p.singleton=1 AND p.mode='enabled' AND p.revision=? AND p.source_commit=? AND p.worker_version_id=?"
        +' AND p.canary_nonce IS NULL AND p.canary_subject_hmac IS NULL AND p.canary_free_subject_hmac IS NULL'
        +' AND r.identity=? AND r.digest=? AND NOT EXISTS(SELECT 1 FROM new_a_member_runner_transition)')
    values=tuple(row[key] for key in keys)+(row['old_policy_revision'],row['old_source_commit'],row['old_worker_version_id'],
        row['projection_identity'],row['projection_digest'])
    member_db.query(sql,values)
    rows=member_db.query('SELECT * FROM new_a_member_runner_transition WHERE singleton=1')
    ca.require(rows == [row] and owner_is_current() is True,'arming unconfirmed; preserve intent and read back before retry')
    return digest(row)


def cleanup_transition(plan, *, member_db, fresh_reader, owner_is_current, reserve_cleanup):
    """Retain the exact original externally, then delete only the completed row."""
    ca.require(owner_is_current() is True,'existing exclusive release owner required')
    actual=fresh_reader();old,new=plan['old'],plan['new']
    ca.require(actual['marker']==plan['marker'] and actual['live_traffic_percent']==100
        and actual['runtime']['activation_verified'] is True,'fresh complete provider, primary and runtime proof required')
    policy=actual['policy'];runtime=actual['runtime']
    if (policy=={'mode':'enabled','revision':plan['policy']['revision']+1,
                 'source_commit':new['source_commit'],'worker_version_id':new['version_id']}
            and actual['version_id']==new['version_id'] and runtime['source_commit']==new['source_commit']):
        outcome='finalized'
    elif (policy==plan['policy'] and actual['version_id']==old['version_id']
            and runtime['source_commit']==old['source_commit'] and runtime['activation_sha256']==old['activation_sha256']
            and runtime['remote_source_commit']==old['source_commit']):
        outcome='rolled_back'
    else:raise ValueError('do not clean an unresolved transition or override an intentional OFF/canary')
    row=plan['row']
    ca.require(member_db.query('SELECT * FROM new_a_member_runner_transition WHERE singleton=1')==[row],
        'exact transition original required before cleanup')
    ca.require(reserve_cleanup(digest(plan),deepcopy(row),outcome) is True,
        'cleanup already attempted; read back the original outcome without retry')
    keys=tuple(row)
    sql=('DELETE FROM new_a_member_runner_transition WHERE '+' AND '.join(key+' IS ?' for key in keys)
        +' AND EXISTS(SELECT 1 FROM new_a_member_release_policy WHERE singleton=1 AND mode=? AND revision=?'
        +' AND source_commit=? AND worker_version_id=? AND canary_nonce IS NULL'
        +' AND canary_subject_hmac IS NULL AND canary_free_subject_hmac IS NULL)'
        +' AND EXISTS(SELECT 1 FROM private_projection_ready WHERE singleton=1 AND identity=? AND digest=?)')
    values=tuple(row[key] for key in keys)+(policy['mode'],policy['revision'],policy['source_commit'],policy['worker_version_id'],
        plan['marker']['identity'],plan['marker']['digest'])
    member_db.query(sql,values)
    def stable(value):
        runtime=value['runtime']
        return (value['marker'],value['policy'],value['live_traffic_percent'],value['version_id'],
            runtime['source_commit'],runtime['activation_verified'],runtime['activation_sha256'],runtime['remote_source_commit'])
    ca.require(member_db.query('SELECT * FROM new_a_member_runner_transition WHERE singleton=1')==[]
        and stable(fresh_reader())==stable(actual) and owner_is_current() is True,'cleanup unconfirmed; independently reconcile before retry')
    return {'outcome':outcome,'original_transition_sha256':digest(row),'removed_exact_row':True}
