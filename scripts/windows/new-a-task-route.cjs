// 既存task-entryへ差し込む新A契約確認。タスク定義・時刻・設定は変更しない。
'use strict';
const ENTRY='new-a-verified-daily-v1';
function newATaskPlan(task,date,prior,existingRecoveryPlan){
 if(task==='cloud-5')return {action:'separate-reminder',entry:null};
 if(!['cloud-2','cloud-3'].includes(task))throw Error('unexpected_daily_task');
 if(prior?.date<date&&prior.identity==='NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1'
  &&prior.status==='PUBLICATION_COMPLETE_NOTIFICATION_DATE_HELD'&&prior.ok===false
  &&prior.analysisComplete===true&&prior.productionPublished===true&&prior.notificationsSent===0
  &&prior.new_a?.entry===ENTRY&&prior.new_a.owner_publication_verified===true
  &&/^[a-f0-9]{64}$/.test(prior.origin_sha256||'')&&/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||''))
  return{action:'recover-late-notifications',entry:ENTRY,notificationOnly:true};
 if(prior?.date===date&&prior.ok===true&&prior.businessDay===false&&prior.skipped==='bank_holiday')return{action:'complete',entry:ENTRY,marketClosed:true};
 if(prior?.date===date||prior?.date<date&&prior?.status==='WAITING_FOR_FUNDAMENTALS'&&prior?.publicationBlocked===true){
  if(prior.new_a?.entry!==ENTRY||prior.new_a?.strategy!=='A_BASE')return {action:'reconcile',entry:ENTRY,reason:'Existing same-day legacy or unknown receipt is not proof of New A completion'};
  if(prior.status==='WAITING_FOR_FUNDAMENTALS'){
   const unpublished=prior.identity==='WEAK_EARLY_CLOUD_DAILY_V1'&&prior.ok===false&&prior.completedAt
    &&prior.dataPublicationComplete===false&&prior.publicationBlocked===true&&prior.new_a.owner_publication_verified===false
    &&/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||'')
    &&prior.publicationReadiness?.status==='WAITING_FOR_FUNDAMENTALS'&&prior.publicationReadiness.ready===false
    &&prior.publicationReadiness.snapshot_sha256===prior.new_a.snapshot_sha256
    &&prior.notifications?.external_sends===0&&prior.notifications.notification_staged===false;
   if(unpublished)return{action:'recover-unpublished-fundamentals',entry:ENTRY,fundamentalOnly:true,unpublished:true,
    reason:'The original unpublished snapshot and claim are retained until all analysis is verified; do not redetect or publish'};
   const ready=prior.identity==='WEAK_EARLY_CLOUD_DAILY_V1'&&prior.ok===false&&prior.completedAt&&prior.dataPublicationComplete===true
    &&prior.new_a.owner_publication_verified===true&&/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||'')
    &&prior.notificationReadiness?.ready===false&&prior.notifications?.notification_staged===false
    &&prior.notifications.external_sends===0;
   return ready?{action:'recover-fundamentals',entry:ENTRY,fundamentalOnly:true,reason:'Published daily data is frozen; recover only retained fundamentals and unfinished publication/notification'}
    :{action:'reconcile',entry:ENTRY,reason:'Waiting fundamental receipt lacks its terminal published-data and no-new-notification evidence'};
  }
  if(prior.identity==='NEW_A_UNPUBLISHED_FUNDAMENTAL_DELIVERY_V1'){
   const complete=prior.ok===true&&prior.status==='COMPLETE'&&prior.detectionExecuted===false&&prior.productionPublished===true
    &&prior.new_a.owner_publication_verified===true&&/^[a-f0-9]{64}$/.test(prior.origin_sha256||'')
    &&prior.notificationReconciliation?.pending_discord_messages===0;
   return complete?{action:'complete',entry:ENTRY,recoveredUnpublished:true}
    :{action:'reconcile',entry:ENTRY,reason:'Unpublished continuation lacks complete ordinary publication and delivery'};
  }
  const finite=prior.date==='2026-11-17'&&prior.executionDate==='2026-11-18'&&prior.new_a.operational_publication_verified===true&&prior.new_a.operational_scope==='FINITE_NOV17_NATIVE_ONCE'&&prior.new_a.owner_publication_verified===false&&prior.new_a.owner_http_observed===false;
  if(prior.ok===true&&(!/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||'')||(prior.new_a.owner_publication_verified!==true&&!finite)))return {action:'reconcile',entry:ENTRY,reason:'New A completion lacks verified publication'};
 }
 return {...existingRecoveryPlan(prior,date),entry:ENTRY};
}
module.exports={newATaskPlan,ENTRY};
