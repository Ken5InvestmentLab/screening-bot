"""Read the accepted production owner identity and suggest the normal OAuth step.

This personal-PC observer uses the existing native release readers. It never
reads browser cookies or performs an OAuth/account/role/settings write.
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
OPS = Path.home() / 'Documents/Codex/Cloud_role_codex_takeover_20261119'
sys.path[:0] = [str(REPO), str(OPS)]


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def main():
    from cloud_release_git_blob_cache import immutable_git_reads
    from production_member_handoff_readers import deployment_observation
    from weak_early_beta.new_a import continuing_transition as transition
    from weak_early_beta.new_a.files import read, private_root
    from weak_early_beta.new_a.owner_auth_diagnostics import diagnose
    from weak_early_beta.new_a.publisher import WranglerD1, is_read_only_select
    import requests

    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--browser-observation', type=Path)
    args = parser.parse_args()
    require(Path.cwd().resolve() == REPO, 'configured operating checkout required')
    cfg = read(REPO / '.cache/weak_early_beta/daily-runner.config.json')
    require(Path(cfg['repoPath']).resolve() == REPO, 'operating config differs')
    transport = OPS / 'fund-rel'
    with immutable_git_reads([REPO]):
        accepted = transition.ordinary_runtime_release(REPO)
        require(accepted is not None, 'accepted ordinary source required')
        before = deployment_observation(REPO, accepted, transport=transport, node=cfg['nodePath'])
    cli = transport / 'weak-early-beta-gate/node_modules/wrangler/bin/wrangler.js'
    raw = subprocess.check_output([cfg['nodePath'], str(cli), 'versions', 'view', before['version_id'],
        '--name', 'tentei-kyokuchi-cloud', '--json'], cwd=transport / 'weak-early-beta-gate',
        encoding='utf-8', timeout=90)
    version = json.loads(raw)
    bindings = []
    def walk(value):
        if isinstance(value, dict):
            if value.get('name') in {'CLOUD_OWNER_DISCORD_ID', 'CLOUD_OWNER_ONLY_ENABLED'}:
                bindings.append(value)
            for child in value.values(): walk(child)
        elif isinstance(value, list):
            for child in value: walk(child)
    walk(version)
    owner_rows = [v for v in bindings if v.get('name') == 'CLOUD_OWNER_DISCORD_ID' and v.get('type') == 'plain_text']
    mode_rows = [v for v in bindings if v.get('name') == 'CLOUD_OWNER_ONLY_ENABLED' and v.get('type') == 'plain_text']
    require(len(owner_rows) == len(mode_rows) == 1, 'exact runtime owner binding unavailable')
    owner = owner_rows[0]['text']
    require(isinstance(owner, str) and re.fullmatch(r'\d{17,20}', owner), 'runtime owner ID invalid')
    values = {}
    for path in (REPO / '.env', REPO / 'weak-early-beta-gate/.env'):
        if path.is_file():
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                if '=' in line and not line.lstrip().startswith('#'):
                    key, value = line.split('=', 1)
                    values[key.strip()] = value.strip().strip('"').strip("'")
    token = next((values[k] for k in ('DISCORD_TOKEN', 'DISCORD_BOT_TOKEN') if values.get(k)), None)
    require(token is not None, 'existing read-only Bot credential required')
    response = requests.get('https://discord.com/api/v10/users/' + owner,
        headers={'Authorization': 'Bot ' + token, 'User-Agent': 'Cloud-owner-identity-readback/1.0'}, timeout=30)
    require(response.status_code == 200, 'official owner profile unavailable')
    profile = response.json()
    query = ('SELECT source_commit,route,status,strategy,api_contract_verified,observed_at_ms,version_id '
             'FROM new_a_protected_owner_observations_v1 WHERE source_commit=? AND worker=? '
             'ORDER BY observed_at_ms DESC LIMIT 16')
    require(is_read_only_select(query), 'read-only primary query required')
    db = WranglerD1(transport, private_root(transport) / 'sql', execute=True, node=cfg['nodePath'], require_primary=True)
    try:
        observations = db.query(query, (before['source_commit'], 'tentei-kyokuchi-cloud'))
    finally:
        db.close()
    with immutable_git_reads([REPO]):
        after = deployment_observation(REPO, accepted, transport=transport, node=cfg['nodePath'])
    require(all(before[k] == after[k] for k in ('source_commit', 'version_id', 'deployment_id',
        'build_input_sha256', 'policy_sha256', 'active_owner_sha256')), 'production changed during diagnostics')
    browser = read(args.browser_observation) if args.browser_observation else {}
    if browser:
        recorded = datetime.datetime.fromisoformat(browser['observed_at'].replace('Z', '+00:00'))
        require(recorded.tzinfo is not None, 'timezone required for browser observation')
        age = datetime.datetime.now(datetime.timezone.utc) - recorded
        require(datetime.timedelta() <= age <= datetime.timedelta(minutes=5),
                'fresh browser observation required')
    # Browser input cannot override authoritative runtime identity or primary rows.
    observation = {k: browser[k] for k in ('access', 'oauth_url', 'oauth_url_source', 'saved_accounts',
        'requires_password', 'requires_personal_confirmation') if k in browser}
    observation.update(schema='NEW_A_HOST_OWNER_AUTH_OBSERVATION_V1',
        observed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), source_commit=before['source_commit'],
        deployed_at=before['deployed_at'], version_id=before['version_id'], owner_identity=dict(configured_discord_id=owner,
            profile_id=profile.get('id'), owner_only_enabled=mode_rows[0].get('text', '').strip().lower() == 'true',
            binding_source='EXACT_CURRENT_WORKER_VERSION_PLAIN_TEXT', profile_source='DISCORD_OFFICIAL_USER_GET',
            version_id=before['version_id']), route_evidence_source='D1_PRIMARY_PROTECTED_OWNER_OBSERVATIONS',
        protected_owner_observations=observations)
    decision = diagnose(observation)
    # Print only the non-secret owner identification and bounded next action.
    print(json.dumps(dict(decision=decision, expected_owner=dict(id=profile.get('id'),
        username=profile.get('username')), provider={k: before[k] for k in ('source_commit', 'version_id', 'deployment_id')},
        external_writes=0), ensure_ascii=False))
    return 0 if decision['ready'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
