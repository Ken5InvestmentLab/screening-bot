"""One newly reviewed, exact finite owner operation. Legacy caps are unchanged.
This contract grants no provider, Git, member or notification authority.
Only original actual primary owner/intention readers can authorize a hold.
"""
from datetime import timedelta
import re
from . import continuing_acceptance as ca
from .files import digest
SCHEMA='NEW_A_ONE_TIME_NOTIFICATION_RELEASE_WINDOW_V1'
PURPOSE='COMPLETE_ORIGINAL_2026_12_30_WEB_AND_NOTIFICATION_REPAIR'
ALLOWED_MINUTES=(90,120,180)
_HEX=re.compile('[a-f0-9]{64}')
_OID=re.compile('[a-f0-9]{40}')
FIELDS=frozenset(('schema','purpose','one_time','minutes','old_source','candidate_source',
    'source_review_sha256','capacity_review_sha256','owner_message_id','owner_message_sha256','minted_at','not_after'))
def require(value):ca.require(value,'exact one-time notification release duration review required')
def checked(scope,*,old_source,candidate_source,owner_message_id,owner_message_sha256,not_after,
            source_review_sha256=None,now=None):
    require(type(scope) is dict and set(scope)==FIELDS and scope['schema']==SCHEMA and scope['purpose']==PURPOSE
        and scope['one_time'] is True and type(scope['minutes']) is int and scope['minutes'] in ALLOWED_MINUTES
        and _OID.fullmatch(str(old_source)) is not None and _OID.fullmatch(str(candidate_source)) is not None
        and old_source!=candidate_source and scope['old_source']==old_source and scope['candidate_source']==candidate_source
        and isinstance(owner_message_id,str) and bool(owner_message_id) and scope['owner_message_id']==owner_message_id
        and _HEX.fullmatch(str(owner_message_sha256)) is not None and scope['owner_message_sha256']==owner_message_sha256
        and all(_HEX.fullmatch(str(scope[k])) is not None for k in ('source_review_sha256','capacity_review_sha256'))
        and (source_review_sha256 is None or scope['source_review_sha256']==source_review_sha256)
        and scope['not_after']==not_after)
    minted=ca.timestamp(scope['minted_at']);end=ca.timestamp(not_after)
    require(end-minted==timedelta(minutes=scope['minutes']))
    if now is not None:require(minted<=now<end)
    return dict(scope)
def checked_intent(intent,*,operation,source_review_sha256=None,now=None):
    require(type(intent) is dict and intent.get('schema')=='NEW_A_RELEASE_MAINTENANCE_INTENT_V1'
        and intent.get('scope')=='EXACT_NEW_A_CLOUD_RELEASE_WINDOW'
        and digest(intent)==operation and 'extended_window' in intent)
    return checked(intent['extended_window'],old_source=intent['old']['source_commit'],candidate_source=intent['candidate_source'],
        owner_message_id=intent['owner_message_id'],owner_message_sha256=intent['owner_message_sha256'],
        not_after=intent['not_after'],source_review_sha256=source_review_sha256,now=now)

