"""Targeted finite extension tests; no actual provider/Git/native/account/DB."""
import datetime as dt
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase,main
from unittest.mock import patch
from weak_early_beta.new_a import one_time_notification_window as w
from weak_early_beta.new_a import release_maintenance as m
from weak_early_beta.new_a import member_release_continuity as c
from weak_early_beta.new_a.files import digest
NOW=dt.datetime(2026,12,31,13,20,tzinfo=dt.timezone.utc)
OLD='a'*40;NEW='b'*40;OWNER='owner-exact-fixture';TEXT='1'*64;CAP='2'*64
SOURCE={'schema':c.RESTORED_NOTICE_REVIEW_SCHEMA,'accepted_owner_source':OLD,
    'candidate_source':NEW,'unchanged_auth_sha256':'3'*64,'transition_kind':'reviewed_worker'}
def scope(minutes=90):
    return dict(schema=w.SCHEMA,purpose=w.PURPOSE,one_time=True,minutes=minutes,old_source=OLD,
        candidate_source=NEW,owner_message_id=OWNER,owner_message_sha256=TEXT,
        source_review_sha256=digest(SOURCE),capacity_review_sha256=CAP,minted_at=NOW.isoformat(),
        not_after=(NOW+dt.timedelta(minutes=minutes)).isoformat())
def intent(s):
    return dict(schema='NEW_A_RELEASE_MAINTENANCE_INTENT_V1',scope='EXACT_NEW_A_CLOUD_RELEASE_WINDOW',repository='fixture',
        old={'source_commit':OLD},candidate_source=NEW,owner_message_id=OWNER,owner_message_sha256=TEXT,
        not_after=s['not_after'],extended_window=s)
def ms(x):return int(x.timestamp()*1000)
def sample(minutes=90,arm_delay=30,row_minutes=90):
    s=scope(minutes);it=intent(s);begin=NOW+dt.timedelta(minutes=arm_delay)
    end=min(NOW+dt.timedelta(minutes=minutes),begin+dt.timedelta(minutes=row_minutes))
    old={'source_commit':OLD,'version_id':'00000000-0000-0000-0000-000000000001','build_input_sha256':'4'*64}
    new={'source_commit':NEW,'version_id':'00000000-0000-0000-0000-000000000002','build_input_sha256':'5'*64}
    ci=dict(schema=c.CI_SCHEMA,source_commit=NEW,worker='tentei-kyokuchi-cloud',workflow='weak-early-beta-report-deploy.yml',
        status='completed',conclusion='success',versions_upload=True,standard_wrangler_deploy=False,published=False,
        synthetic=False,run_id=1,tag='cloud-deploy-continuity-fixture',version_id=new['version_id'],build_input_sha256=new['build_input_sha256'],
        raw_log_sha256='6'*64)
    policy=dict(mode='enabled',revision=10,source_commit=OLD,worker_version_id=old['version_id'])
    import json
    marker=dict(identity=json.dumps(dict(status='READY',dataset_id='fixture',revision=1,as_of='2026-12-29',source_version='7'*64)),
                digest='8'*64)
    owner=dict(schema='NEW_A_NATIVE_CONTINUITY_REVIEW_V1',current_owner_verified=True,same_creator_official_desktop=True,
        later_inputs_reviewed=True,withdrawn=False,source_review_sha256=digest(SOURCE),message_sha256=TEXT)
    return dict(old=old,new=new,policy=policy,marker=marker,source_review=SOURCE,owner_review=owner,upload_ci=ci,
        unchanged_auth_sha256=SOURCE['unchanged_auth_sha256'],starts_at_ms=ms(begin),expires_at_ms=ms(end),
        watchdog_reader=lambda *_:True,now_ms=ms(begin),release_hold_not_after_ms=ms(NOW+dt.timedelta(minutes=minutes)),
        extended_maintenance_intent=it,extended_maintenance_operation=digest(it))
class Window(TestCase):
    def test_explicit_90_120_180(self):
        for minutes in (90,120,180):
            s=scope(minutes);it=intent(s)
            self.assertEqual(w.checked_intent(it,operation=digest(it),source_review_sha256=digest(SOURCE),now=NOW),s)
    def test_wrong_scope_or_old_owner_or_digest(self):
        for key,v in (('minutes',240),('purpose','different'),('owner_message_sha256','f'*64),('candidate_source','c'*40),
                      ('one_time',False),('capacity_review_sha256','')):
            s=scope();s[key]=v;it=intent(s)
            it['owner_message_sha256']=TEXT;it['candidate_source']=NEW
            with self.subTest(key=key),self.assertRaises(ValueError):w.checked_intent(it,operation=digest(it),now=NOW)
    def test_wrong_day_duration_end_or_operation(self):
        s=scope(180);it=intent(s)
        with self.assertRaises(ValueError):w.checked_intent(it,operation='9'*64,now=NOW)
        s['not_after']=(NOW+dt.timedelta(minutes=181)).isoformat();it=intent(s)
        with self.assertRaises(ValueError):w.checked_intent(it,operation=digest(it),now=NOW)
    def test_expiry_equal_reject(self):
        s=scope();it=intent(s)
        with self.assertRaises(ValueError):w.checked_intent(it,operation=digest(it),now=NOW+dt.timedelta(minutes=90))
class Continuity(TestCase):
    def test_legacy_59_unchanged(self):
        x=sample(90,arm_delay=0);x.pop('extended_maintenance_intent');x.pop('extended_maintenance_operation')
        with self.assertRaisesRegex(ValueError,'59-minute'):c.prepare(**x)
        x['release_hold_not_after_ms']=x['expires_at_ms']=ms(NOW+dt.timedelta(minutes=59))
        y=c.prepare(**x);self.assertNotIn('extended_window_sha256',y)
    def test_120_180_own_row_and_h(self):
        for minutes in (90,120,180):
            x=sample(minutes);y=c.prepare(**x)
            self.assertEqual(y['rollback_at_ms'],x['expires_at_ms']-5*60*1000)
            self.assertLessEqual(y['row']['expires_at_ms']-y['row']['starts_at_ms'],90*60*1000)
            self.assertEqual(y['extended_maintenance_operation'],x['extended_maintenance_operation'])
            self.assertEqual(y['extended_window_sha256'],digest(x['extended_maintenance_intent']['extended_window']))
    def test_180_row91_reject(self):
        x=sample(180,arm_delay=30,row_minutes=91)
        with self.assertRaisesRegex(ValueError,'finite unchanged'):c.prepare(**x)
    def test_original_hold_not_extended(self):
        x=sample(180);x['release_hold_not_after_ms']+=1
        with self.assertRaisesRegex(ValueError,'exact new original'):c.prepare(**x)
    def test_owner_changed_reject(self):
        x=sample(180);x['owner_review']={**x['owner_review'],'message_sha256':'f'*64}
        with self.assertRaisesRegex(ValueError,'exact new original'):c.prepare(**x)
    def test_watchdog_not_live_reject(self):
        x=sample(180);x['watchdog_reader']=lambda *_:False
        with self.assertRaisesRegex(ValueError,'watchdog'):c.prepare(**x)
class Maintenance(TestCase):
    def test_legacy_90_refuses_before_pair_read(self):
        with patch.object(m.ca,'now',return_value=NOW),patch.object(m,'_observe',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'finite_window_invalid'):
                m.begin_release(Path.cwd(),NEW,not_after=scope()['not_after'],owner_message={},primary_reader=None,
                    owner_authority={},decision_reader=None,pair_reader=None,idle_reader=None)
    def test_extended_wrong_decision_refuses_before_claim(self):
        s=scope(180);observed={'source_commit':OLD}
        with patch.object(m.ca,'now',return_value=NOW),patch.object(m.ca,'primary_message',return_value={'message_id':OWNER,'text_sha256':TEXT}),\
             patch.object(m,'_observe',return_value=(observed,'9'*64)),patch.object(m,'_lock_paths',side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError,'new reviewed finite scope'):
                m.begin_release(Path.cwd(),NEW,not_after=s['not_after'],owner_message={},primary_reader=None,
                    owner_authority={},decision_reader=lambda o,i:dict(schema='NEW_A_HOST_RELEASE_MAINTENANCE_REVIEW_V1',operation_sha256=digest(i),
                        authorized=True,platform_signature_claimed=False),pair_reader=None,idle_reader=None,extended_window=s)
    def test_same_approval_distinct_minted_operation_cannot_claim_again(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            repo=Path(folder).resolve();one=scope(180);first=intent(one)
            later=NOW+dt.timedelta(minutes=1)
            two={**one,'minted_at':later.isoformat(),'not_after':(later+dt.timedelta(minutes=180)).isoformat()}
            second=intent(two)
            self.assertNotEqual(digest(first),digest(second))
            with patch.object(m.ca,'now',return_value=later):
                m._reserve_one_time_window(repo,digest(first),first)
                with self.assertRaisesRegex(ValueError,'already_exists'):
                    m._reserve_one_time_window(repo,digest(second),second)
            claims=list(repo.rglob('claimed.json'));self.assertEqual(len(claims),1)
            self.assertEqual(m.read(claims[0])['operation_sha256'],digest(first))
            self.assertFalse(m.read(claims[0])['authorizes_new_operation'])

    def test_exact_extended_intent_before_claim_fixture_stops(self):
        s=scope(180);observed={'source_commit':OLD};seen=[]
        def decision(o,i):
            seen.append(i)
            return dict(schema='NEW_A_HOST_RELEASE_MAINTENANCE_REVIEW_V1',operation_sha256=digest(i),authorized=True,
                platform_signature_claimed=False,extended_window_sha256=digest(s),independent_capacity_review_sha256=CAP)
        with patch.object(m.ca,'now',return_value=NOW),patch.object(m.ca,'primary_message',return_value={'message_id':OWNER,'text_sha256':TEXT}),\
             patch.object(m,'_observe',return_value=(observed,'9'*64)),patch.object(m,'_lock_paths',side_effect=RuntimeError('fixture stops before lock')):
            with self.assertRaisesRegex(RuntimeError,'fixture stops'):
                m.begin_release(Path.cwd(),NEW,not_after=s['not_after'],owner_message={},primary_reader=None,
                    owner_authority={},decision_reader=decision,pair_reader=None,idle_reader=None,extended_window=s)
        self.assertEqual(seen[0]['extended_window'],s)
if __name__=='__main__':main(verbosity=2)

