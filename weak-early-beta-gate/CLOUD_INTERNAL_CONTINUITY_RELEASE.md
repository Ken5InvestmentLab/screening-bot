# 既存画面の閲覧を維持する内部切替

この段階は日次復旧に必要な検出出力の厳密互換修正と、承認済みの旧版を
切替中も閲覧できる内部処理だけを対象にする。画面アセット、メンテナンス文言、
共通調査手順は変更しない。後半は同じ本人の2段階指示と実日次完了を別途照合し、
別のexact source審査・binding・公開証跡で行う。

旧・新Worker、source/build/UUID、旧enabled policy、3DB、同じREADYを1対1に
束縛した有限遷移だけを認める。通常のロール、本人session、Free/Premium、
キャンペーン期限、個人設定、raw APIの拒否を維持し、OFF/canaryを上書きしない。
通知の資格や送信許可には遷移を使わない。本人の通知GET/HEADは既存の設定を
返し、既存APIのavailable/public_keyで新規操作の開始を抑止する。変更操作は拒否する。

未配信版のupload CIと、本配信100%・実nonceの確認は独立した証跡にする。
旧normal CIや過去effective-OFFの意味を変更しない。旧runnerタグを新hostへ
誤指定した場合はupload前に停止し、過去のworkflowとCI証跡は保持する。

正式holdはpush前に最大59分で確保し、延長しない。全件の事前審査を済ませ、
残45分以上の場合だけ切替を開始する。既存の正式D1手順で追加表0009を一度
適用し、旧policy/公開データ/SENTを保持する。実schema読戻し前に新Workerを配信しない。

新100%後の正式candidate受入と同世代データ全件再検証をcanonical選択前に済ませる。
残20分未満なら選択せず旧100%へ戻す。選択前の復旧は、現行canonicalとactivationが
旧版のままの場合だけ、個別に審査した正規のprovider/remote CAS手順を使う。
54分の有限watchdogは同じrelease ownerに属し、別schedulerや通知を作らない。

canonical選択後は審査済み新pairへ前進する。旧activationの単純上書きや履歴の巻戻しは
行わず、保存済みstage receipt、fresh pointer、exact policy CAS、独立の全件再読込、
本人HTTPと匿名/raw拒否、遷移のexact cleanupを完了して通常のholdを閉じる。
選択結果やCASが不明なら原操作を読戻し、再送しない。

HELD中は当日の未完を完了扱いにしない。公開元の既存成功原本と実READY、当日の
WAITING原本/7件claim/cutoff、最新SENTを別々に実証し、現在のlatest-runを過去版へ
書き換えない。参照領域数は実manifestに合わせ、48/49や6/5を固定条件にしない。
JST日付や休場日の境界をまたいでも、対象日・READY・期限を推測で更新しない。

隔離試験は実会員証跡の代用ではない。本番着手前に最終source、helper pins、native全件、
実primary、復旧境界を独立照合する。provider/端末/プロセス自体の障害まで無停止を保証せず、
未確認を成功と記録しない。
