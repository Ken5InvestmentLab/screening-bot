"""Read-only owner OAuth guidance. This module never grants authorization."""
import argparse
import datetime
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

SCHEMA = 'NEW_A_OWNER_AUTH_DIAGNOSTICS_V1'
SCOPES = frozenset({'identify', 'guilds.members.read'})
ORIGIN = 'https://tentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev'
ROUTES = frozenset({'/weak_early_beta_latest.html', '/api/cloud/new-a-finite/access'})


def oauth_scope_is_unchanged(url):
    parsed = urlsplit(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    return (parsed.scheme == 'https' and parsed.netloc == 'discord.com'
            and parsed.path in {'/oauth2/authorize', '/api/oauth2/authorize'}
            and len(query.get('scope', [])) == 1
            and frozenset(query['scope'][0].split()) == SCOPES and len(query['scope'][0].split()) == 2
            and query.get('response_type') == ['code']
            and query.get('redirect_uri') == [ORIGIN + '/auth/callback']
            and len(query.get('state', [])) == 1 and bool(query['state'][0]))


def diagnose(observation, *, now=None):
    """Return a bounded next action; all unproved cases remain incomplete."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    base = dict(schema=SCHEMA, ready=False, workflow_complete=False, external_writes=0,
                notification_authorized=False, daily_start_authorized=False)
    def result(action, reason, **extra):
        return dict(base, action=action, reason=reason, **extra)
    if observation.get('schema') != 'NEW_A_HOST_OWNER_AUTH_OBSERVATION_V1':
        return result('hold', 'unverified_observation_schema')
    try:
        observed = datetime.datetime.fromisoformat(observation['observed_at'].replace('Z', '+00:00'))
        fresh = observed.tzinfo is not None and datetime.timedelta() <= now - observed <= datetime.timedelta(minutes=5)
    except (KeyError, TypeError, ValueError):
        fresh = False
    if not fresh:
        return result('read_fresh_identity', 'stale_or_unverified_identity')
    identity = observation.get('owner_identity', {})
    owner = identity.get('configured_discord_id')
    if (not isinstance(owner, str) or not re.fullmatch(r'\d{17,20}', owner)
            or identity.get('profile_id') != owner
            or identity.get('owner_only_enabled') is not True
            or identity.get('binding_source') != 'EXACT_CURRENT_WORKER_VERSION_PLAIN_TEXT'
            or identity.get('profile_source') != 'DISCORD_OFFICIAL_USER_GET'
            or identity.get('version_id') != observation.get('version_id')
            or not observation.get('version_id') or not observation.get('source_commit')):
        return result('read_fresh_identity', 'owner_identity_not_proven')
    response = observation.get('access', {})
    try:
        deployed_at = datetime.datetime.fromisoformat(observation['deployed_at'].replace('Z', '+00:00'))
        deployment_ms = deployed_at.timestamp() * 1000 if deployed_at.tzinfo is not None else None
    except (KeyError, TypeError, ValueError):
        deployment_ms = None
    rows = observation.get('protected_owner_observations', [])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        return result('hold', 'invalid_primary_route_observations')
    good = []
    if observation.get('route_evidence_source') == 'D1_PRIMARY_PROTECTED_OWNER_OBSERVATIONS':
        for row in rows:
            try:
                age = now.timestamp() * 1000 - row['observed_at_ms']
                valid = (row.get('route') in ROUTES and row.get('status') == 200
                         and row.get('version_id') == observation['version_id']
                         and row.get('source_commit') == observation['source_commit']
                         and row.get('strategy') == 'A_BASE'
                         and row.get('api_contract_verified') == int(row.get('route') == '/api/cloud/new-a-finite/access')
                         and deployment_ms is not None and row['observed_at_ms'] >= deployment_ms
                         and 0 <= age <= 900000)
            except (KeyError, TypeError, ValueError):
                valid = False
            if valid:
                good.append(row)
    if (response.get('status') == 200 and response.get('authorized') is True
            and {r['route'] for r in good} == ROUTES
            and any(abs(a['observed_at_ms'] - b['observed_at_ms']) <= 300000
                    for a in good for b in good if a['route'] != b['route'])):
        return dict(result('continue_normal_acceptance', 'fresh_owner_routes_verified'), ready=True)
    if observation.get('requires_password') or observation.get('requires_personal_confirmation'):
        return result('manual_owner_authentication', 'personal_authentication_required')
    if response.get('status') in {429, 500, 502, 503, 504}:
        return result('hold', 'authorization_service_unavailable')
    if response.get('authorized') is True:
        return result('observe_fresh_routes', 'fresh_paired_primary_routes_required')
    if response.get('reason') != 'owner_only':
        return result('hold', 'unclassified_access_failure')
    if not observation.get('oauth_url'):
        return result('open_existing_oauth_login', 'owner_only_requires_normal_oauth', login_url=ORIGIN + '/auth/login')
    if (observation.get('oauth_url_source') != 'NORMAL_SERVER_AUTH_LOGIN_REDIRECT'
            or not oauth_scope_is_unchanged(observation['oauth_url'])):
        return result('hold', 'oauth_origin_redirect_or_scope_changed')
    accounts = observation.get('saved_accounts', [])
    if not isinstance(accounts, list) or not all(isinstance(a, dict) for a in accounts):
        return result('hold', 'invalid_saved_account_observations')
    matched = [a for a in accounts if a.get('discord_id') == owner
               and a.get('identity_source') == 'OBSERVED_NORMAL_ACCOUNT_UI']
    if len(matched) == 1:
        return result('select_existing_owner_account', 'exact_saved_owner_id_match', discord_id=owner)
    return result('manual_owner_authentication', 'no_unique_proven_saved_owner_account')


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--observation', type=Path, required=True)
    args = parser.parse_args()
    decision = diagnose(json.loads(args.observation.read_bytes()))
    print(json.dumps(decision, ensure_ascii=False))
    # A useful diagnostic is never a successful release/start/notification receipt.
    return 0 if decision['ready'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
