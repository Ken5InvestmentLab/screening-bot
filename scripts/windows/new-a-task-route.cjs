// 既存task-entryへ差し込む新A契約確認。タスク定義・時刻・設定は変更しない。
'use strict';
const ENTRY='new-a-verified-daily-v1';
function newATaskPlan(task,date,prior,existingRecoveryPlan){
 if(task==='cloud-5')return {action:'separate-reminder',entry:null};
 if(!['cloud-2','cloud-3'].includes(task))throw Error('unexpected_daily_task');
 if(prior?.date===date&&prior.ok===true&&prior.businessDay===false&&prior.skipped==='bank_holiday')return{action:'complete',entry:ENTRY,marketClosed:true};
 if(prior?.date===date){
  if(prior.new_a?.entry!==ENTRY||prior.new_a?.strategy!=='A_BASE')return {action:'reconcile',entry:ENTRY,reason:'Existing same-day legacy or unknown receipt is not proof of New A completion'};
  if(prior.status==='WAITING_FOR_FUNDAMENTALS'){
   const ready=prior.identity==='WEAK_EARLY_CLOUD_DAILY_V1'&&prior.ok===false&&prior.completedAt&&prior.dataPublicationComplete===true
    &&prior.new_a.owner_publication_verified===true&&/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||'')
    &&prior.notificationReadiness?.ready===false&&prior.notifications?.notification_staged===false
    &&prior.notifications.external_sends===0;
   return ready?{action:'recover-fundamentals',entry:ENTRY,fundamentalOnly:true,reason:'Published daily data is frozen; recover only retained fundamentals and unfinished publication/notification'}
    :{action:'reconcile',entry:ENTRY,reason:'Waiting fundamental receipt lacks its terminal published-data and no-new-notification evidence'};
  }
  const finite=prior.date==='2026-11-17'&&prior.executionDate==='2026-11-18'&&prior.new_a.operational_publication_verified===true&&prior.new_a.operational_scope==='FINITE_NOV17_NATIVE_ONCE'&&prior.new_a.owner_publication_verified===false&&prior.new_a.owner_http_observed===false;
  if(prior.ok===true&&(!/^[a-f0-9]{64}$/.test(prior.new_a.snapshot_sha256||'')||(prior.new_a.owner_publication_verified!==true&&!finite)))return {action:'reconcile',entry:ENTRY,reason:'New A completion lacks verified publication'};
 }
 return {...existingRecoveryPlan(prior,date),entry:ENTRY};
}
module.exports={newATaskPlan,ENTRY};
