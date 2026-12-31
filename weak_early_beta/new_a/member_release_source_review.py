"""Read-only review of the exact Git-tree delta for the member-only rollout."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from . import continuing_acceptance as acceptance
from .approval_git import approval_git, path_delta, review_delta


CONFIG = "weak-early-beta-gate/wrangler.jsonc"
ENTRY = "weak-early-beta-gate/src/index.ts"
PRESENTATION = "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js"
INITIAL_REVIEW_SCHEMA = "NEW_A_MEMBER_RELEASE_SOURCE_REVIEW_V1"
PRESENTATION_REVIEW_SCHEMA = "NEW_A_MEMBER_PRESENTATION_SUCCESSOR_SOURCE_REVIEW_V1"
COMPLETED_TIMING_REVIEW_SCHEMA = "NEW_A_MEMBER_COMPLETED_TIMING_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_SUCCESSOR_SOURCE_REVIEW_V1"
ROLE_ONLY_REVIEW_SCHEMA = "NEW_A_MEMBER_ROLE_ONLY_SUCCESSOR_SOURCE_REVIEW_V1"
JOURNAL_REVIEW_SCHEMA = "NEW_A_MEMBER_JOURNAL_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_POPUP_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_POPUP_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_IMPACT_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_IMPACT_SUCCESSOR_SOURCE_REVIEW_V1"
CLOUD_UI_REVIEW_SCHEMA = "NEW_A_MEMBER_CLOUD_UI_SUCCESSOR_SOURCE_REVIEW_V1"
CLOUD_UI_POLISH_REVIEW_SCHEMA = "NEW_A_MEMBER_CLOUD_UI_POLISH_SUCCESSOR_SOURCE_REVIEW_V1"
CLOUD_OWNER_REFERENCE_REVIEW_SCHEMA = "NEW_A_MEMBER_CLOUD_OWNER_REFERENCE_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_INLINE_LINKS_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_INLINE_LINKS_SUCCESSOR_SOURCE_REVIEW_V1"
UNIFIED_MEMBER_UI_REVIEW_SCHEMA = "NEW_A_MEMBER_UNIFIED_UI_SUCCESSOR_SOURCE_REVIEW_V1"
LOADING_AND_ZERO_REVIEW_SCHEMA = "NEW_A_MEMBER_LOADING_AND_ZERO_SUCCESSOR_SOURCE_REVIEW_V1"
SHARED_DEFAULTS_REVIEW_SCHEMA = "NEW_A_MEMBER_SHARED_DEFAULTS_SUCCESSOR_SOURCE_REVIEW_V1"
ENTRY_NOTICE_REVIEW_SCHEMA = "NEW_A_MEMBER_ENTRY_NOTICE_SUCCESSOR_SOURCE_REVIEW_V1"
FIXED_TRIAL_FEE_REVIEW_SCHEMA = "NEW_A_MEMBER_FIXED_TRIAL_FEE_SUCCESSOR_SOURCE_REVIEW_V1"
FREE_COMPLETED_ANALYTICS_REVIEW_SCHEMA = "NEW_A_MEMBER_FREE_COMPLETED_ANALYTICS_SUCCESSOR_SOURCE_REVIEW_V1"
SETTLED_PRICE_REVIEW_SCHEMA = "NEW_A_MEMBER_SETTLED_PRICE_SUCCESSOR_SOURCE_REVIEW_V1"
APPROVAL_TIMEOUT_REVIEW_SCHEMA = "NEW_A_MEMBER_APPROVAL_TIMEOUT_SUCCESSOR_SOURCE_REVIEW_V1"
PREMIUM_LEGACY_REVIEW_SCHEMA = "NEW_A_MEMBER_PREMIUM_LEGACY_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_RETENTION_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_RETENTION_SUCCESSOR_SOURCE_REVIEW_V1"
PREMIUM_RUNTIME_REVIEW_SCHEMA = "NEW_A_MEMBER_PREMIUM_RUNTIME_SUCCESSOR_SOURCE_REVIEW_V1"
CARD_DISPLAY_REVIEW_SCHEMA = "NEW_A_MEMBER_CARD_DISPLAY_SUCCESSOR_SOURCE_REVIEW_V1"
PUBLICATION_RECOVERY_REVIEW_SCHEMA = "NEW_A_MEMBER_PUBLICATION_RECOVERY_SUCCESSOR_SOURCE_REVIEW_V1"
CARD_EDITORIAL_REVIEW_SCHEMA = "NEW_A_MEMBER_CARD_EDITORIAL_SUCCESSOR_SOURCE_REVIEW_V1"
HOLD_HEADING_REVIEW_SCHEMA = "NEW_A_MEMBER_HOLD_HEADING_SUCCESSOR_SOURCE_REVIEW_V1"
MEMBER_READY_REVIEW_SCHEMA = "NEW_A_MEMBER_PUBLISHED_GENERATION_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_BATCH_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_BATCH_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_CONTINUATION_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_CONTINUATION_SUCCESSOR_SOURCE_REVIEW_V1"
FREE_HISTORY_PARITY_REVIEW_SCHEMA = "NEW_A_MEMBER_FREE_HISTORY_PARITY_SUCCESSOR_SOURCE_REVIEW_V1"
APPEND_SOURCE_REVIEW_SCHEMA = "NEW_A_MEMBER_APPEND_SOURCE_SUCCESSOR_SOURCE_REVIEW_V1"
CANDIDATE_CARD_REVIEW_SCHEMA = "NEW_A_MEMBER_CANDIDATE_CARD_SUCCESSOR_SOURCE_REVIEW_V1"
APPEND_FUNDAMENTAL_RECOVERY_REVIEW_SCHEMA = "NEW_A_MEMBER_APPEND_FUNDAMENTAL_RECOVERY_SUCCESSOR_SOURCE_REVIEW_V1"
CAPITAL_CUTOFF_REVIEW_SCHEMA = "NEW_A_MEMBER_CAPITAL_CUTOFF_SUCCESSOR_SOURCE_REVIEW_V1"
PORTFOLIO_ASSETS_REVIEW_SCHEMA = "NEW_A_MEMBER_PORTFOLIO_ASSETS_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_RELIABILITY_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_RELIABILITY_SUCCESSOR_SOURCE_REVIEW_V1"
FUNDAMENTAL_COVERAGE_COMPATIBILITY_REVIEW_SCHEMA = "NEW_A_MEMBER_FUNDAMENTAL_COVERAGE_COMPATIBILITY_SUCCESSOR_SOURCE_REVIEW_V1"
HISTORY_DISPLAY_REVIEW_SCHEMA = "NEW_A_MEMBER_HISTORY_DISPLAY_SUCCESSOR_SOURCE_REVIEW_V1"
STATIC_STOCK_LAYOUT_REVIEW_SCHEMA = "NEW_A_MEMBER_STATIC_STOCK_LAYOUT_SUCCESSOR_SOURCE_REVIEW_V1"
COMPACT_WATCH_CARDS_REVIEW_SCHEMA = "NEW_A_MEMBER_COMPACT_WATCH_CARDS_SUCCESSOR_SOURCE_REVIEW_V1"
LABEL_CONTRAST_REVIEW_SCHEMA = "NEW_A_MEMBER_LABEL_CONTRAST_SUCCESSOR_SOURCE_REVIEW_V1"
VERIFIED_FUNDAMENTAL_ORIGINALS_REVIEW_SCHEMA = "NEW_A_MEMBER_VERIFIED_FUNDAMENTAL_ORIGINALS_SUCCESSOR_SOURCE_REVIEW_V1"
HOLDING_CARDS_REVIEW_SCHEMA = "NEW_A_MEMBER_HOLDING_CARDS_SUCCESSOR_SOURCE_REVIEW_V1"
LOADING_PERFORMANCE_REVIEW_SCHEMA = "NEW_A_MEMBER_LOADING_PERFORMANCE_SUCCESSOR_SOURCE_REVIEW_V1"
ISSUER_DATE_AND_CACHE_NAMES_REVIEW_SCHEMA = "NEW_A_MEMBER_ISSUER_DATE_AND_CACHE_NAMES_SUCCESSOR_SOURCE_REVIEW_V1"
ANALYSIS_BEFORE_PUBLICATION_REVIEW_SCHEMA = "NEW_A_MEMBER_ANALYSIS_BEFORE_PUBLICATION_SUCCESSOR_SOURCE_REVIEW_V1"
FONT_SIZE_REVIEW_SCHEMA = "NEW_A_MEMBER_FONT_SIZE_SUCCESSOR_SOURCE_REVIEW_V1"
DAILY_UI_REVIEW_SCHEMA = "NEW_A_MEMBER_DAILY_UI_SUCCESSOR_SOURCE_REVIEW_V1"
HELP_INTRO_REVIEW_SCHEMA = "NEW_A_MEMBER_HELP_INTRO_SUCCESSOR_SOURCE_REVIEW_V1"
PREMIUM_FORMAT_REVIEW_SCHEMA = "NEW_A_MEMBER_PREMIUM_FORMAT_SUCCESSOR_SOURCE_REVIEW_V1"
DISCLOSURE_REPAIR_REVIEW_SCHEMA = "NEW_A_MEMBER_DISCLOSURE_REPAIR_SUCCESSOR_SOURCE_REVIEW_V1"
CHRISTMAS_BETA_REVIEW_SCHEMA = "NEW_A_MEMBER_CHRISTMAS_BETA_SUCCESSOR_SOURCE_REVIEW_V1"
CHRISTMAS_BETA_EXTENSION_REVIEW_SCHEMA = "NEW_A_MEMBER_CHRISTMAS_BETA_EXTENSION_SUCCESSOR_SOURCE_REVIEW_V1"
FUJICCO_EVIDENCE_REVIEW_SCHEMA = "NEW_A_MEMBER_FUJICCO_EVIDENCE_SUCCESSOR_SOURCE_REVIEW_V1"
NEXT_SESSION_EXITS_REVIEW_SCHEMA = "NEW_A_MEMBER_NEXT_SESSION_EXITS_SUCCESSOR_SOURCE_REVIEW_V1"
KAKAKU_OFFICIAL_HTML_REVIEW_SCHEMA = "NEW_A_MEMBER_KAKAKU_OFFICIAL_HTML_SUCCESSOR_SOURCE_REVIEW_V1"
LATE_NOTIFICATIONS_REVIEW_SCHEMA = "NEW_A_MEMBER_LATE_NOTIFICATIONS_SUCCESSOR_SOURCE_REVIEW_V1"
CARD_DETAILS_REVIEW_SCHEMA = "NEW_A_MEMBER_CARD_DETAILS_SUCCESSOR_SOURCE_REVIEW_V1"
SHARED_ORDER_CAP_REVIEW_SCHEMA = "NEW_A_MEMBER_SHARED_ORDER_CAP_SUCCESSOR_SOURCE_REVIEW_V1"
DEFENSIVE_LIMITS_REVIEW_SCHEMA = "NEW_A_MEMBER_DEFENSIVE_LIMITS_SUCCESSOR_SOURCE_REVIEW_V1"
MEMBER_LINKS_REVIEW_SCHEMA = "NEW_A_MEMBER_CAMPAIGN_LINKS_SUCCESSOR_SOURCE_REVIEW_V1"
PRICE_LABELS_REVIEW_SCHEMA = "NEW_A_MEMBER_PRICE_LABELS_SUCCESSOR_SOURCE_REVIEW_V1"
SCROLL_POSITION_REVIEW_SCHEMA = "NEW_A_MEMBER_SCROLL_POSITION_SUCCESSOR_SOURCE_REVIEW_V1"
MONTHLY_SIZING_REVIEW_SCHEMA = "NEW_A_MEMBER_MONTHLY_SIZING_SUCCESSOR_SOURCE_REVIEW_V1"
RESEARCH_PROCEDURE_REVIEW_SCHEMA = "NEW_A_MEMBER_RESEARCH_PROCEDURE_SUCCESSOR_SOURCE_REVIEW_V1"
HISTORY_CAPACITY_REVIEW_SCHEMA = "NEW_A_MEMBER_HISTORY_CAPACITY_SUCCESSOR_SOURCE_REVIEW_V1"
DIVIDEND_BADGE_REVIEW_SCHEMA = "NEW_A_MEMBER_DIVIDEND_BADGE_SUCCESSOR_SOURCE_REVIEW_V1"
DIVIDEND_LABEL_REVIEW_SCHEMA = "NEW_A_MEMBER_DIVIDEND_LABEL_SUCCESSOR_SOURCE_REVIEW_V1"
DIVIDEND_PAYMENT_REVIEW_SCHEMA = "NEW_A_MEMBER_DIVIDEND_PAYMENT_SUCCESSOR_SOURCE_REVIEW_V1"
XML_PUBLICATION_REVIEW_SCHEMA = "NEW_A_MEMBER_XML_PUBLICATION_SUCCESSOR_SOURCE_REVIEW_V1"
EVIDENCE_DATA_REVIEW_SCHEMA = "NEW_A_MEMBER_EVIDENCE_DATA_SUCCESSOR_SOURCE_REVIEW_V1"
MARKET_CALENDAR_REVIEW_SCHEMA = "NEW_A_MEMBER_MARKET_CALENDAR_SUCCESSOR_SOURCE_REVIEW_V1"
CONTINUITY_REVIEW_SCHEMA = "NEW_A_MEMBER_RELEASE_CONTINUITY_SOURCE_REVIEW_V1"
INTERNAL_CONTINUITY_REVIEW_SCHEMA = 'NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1'
NOTICE_REVIEW_SCHEMA = 'NEW_A_MEMBER_NOTIFICATION_CONCURRENT_RELEASE_REVIEW_V1'
RESTORED_NOTICE_REVIEW_SCHEMA = 'NEW_A_MEMBER_RESTORED_CONTINUITY_AND_NOTIFICATION_REVIEW_V1'
LIVE_VIEW_REVIEW_SCHEMA = "NEW_A_MEMBER_LIVE_VIEW_SUCCESSOR_SOURCE_REVIEW_V1"
NOTIFICATION_RESUME_REVIEW_SCHEMA = "NEW_A_MEMBER_NOTIFICATION_RESUME_SUCCESSOR_SOURCE_REVIEW_V1"
STATE_STORAGE_REVIEW_SCHEMA = "NEW_A_MEMBER_STATE_STORAGE_SUCCESSOR_SOURCE_REVIEW_V1"
FILTER_CONTROLS_REVIEW_SCHEMA = "NEW_A_MEMBER_FILTER_CONTROLS_SUCCESSOR_SOURCE_REVIEW_V1"
EVENT_DISPLAY_REVIEW_SCHEMA = "NEW_A_MEMBER_EVENT_DISPLAY_SUCCESSOR_SOURCE_REVIEW_V1"
EVENT_FILTER_REVIEW_SCHEMA = "NEW_A_MEMBER_EVENT_FILTER_SUCCESSOR_SOURCE_REVIEW_V1"
RETAINED_RUNTIME_REVIEW_SCHEMA = "NEW_A_MEMBER_RETAINED_RUNTIME_SUCCESSOR_SOURCE_REVIEW_V1"
VISIBLE_BY_REVIEW_SCHEMA = "NEW_A_MEMBER_VISIBLE_BY_SUCCESSOR_SOURCE_REVIEW_V1"
INDIVIDUAL_HTML_PUBLICATION_REVIEW_SCHEMA = "NEW_A_MEMBER_INDIVIDUAL_HTML_PUBLICATION_SUCCESSOR_SOURCE_REVIEW_V1"
EIR_INSTALLATION_REVIEW_SCHEMA = "NEW_A_MEMBER_EIR_INSTALLATION_SUCCESSOR_SOURCE_REVIEW_V1"
RESEARCH_AND_OWNER_AUTH_REVIEW_SCHEMA = "NEW_A_MEMBER_RESEARCH_AND_OWNER_AUTH_SUCCESSOR_SOURCE_REVIEW_V1"
ZERO_UPDATE_NOTIFICATION_REVIEW_SCHEMA = "NEW_A_MEMBER_ZERO_UPDATE_NOTIFICATION_SUCCESSOR_SOURCE_REVIEW_V1"
CHILD_LOG_REVIEW_SCHEMA = "NEW_A_MEMBER_CHILD_LOG_SUCCESSOR_SOURCE_REVIEW_V1"
PURCHASE_REVIEW_SCHEMA = "NEW_A_MEMBER_PURCHASE_SUCCESSOR_SOURCE_REVIEW_V1"
HELP_LABEL_REVIEW_SCHEMA = "NEW_A_MEMBER_HELP_LABEL_SUCCESSOR_SOURCE_REVIEW_V1"
PUBLICATION_FIRST_REVIEW_SCHEMA = "NEW_A_MEMBER_PUBLICATION_FIRST_SUCCESSOR_SOURCE_REVIEW_V1"
SOURCE_BASELINE_REVIEW_SCHEMA = "NEW_A_MEMBER_SOURCE_BASELINE_SUCCESSOR_SOURCE_REVIEW_V1"
SETTLED_HISTORY_REVIEW_SCHEMA = "NEW_A_MEMBER_SETTLED_HISTORY_SUCCESSOR_SOURCE_REVIEW_V1"
TIERED_SUCCESSOR_SCHEMAS = frozenset({
    CONTINUITY_REVIEW_SCHEMA, INTERNAL_CONTINUITY_REVIEW_SCHEMA, NOTICE_REVIEW_SCHEMA, RESTORED_NOTICE_REVIEW_SCHEMA,
    MARKET_CALENDAR_REVIEW_SCHEMA,
    LIVE_VIEW_REVIEW_SCHEMA,
    NOTIFICATION_RESUME_REVIEW_SCHEMA,
    STATE_STORAGE_REVIEW_SCHEMA,
    FILTER_CONTROLS_REVIEW_SCHEMA,
    EVENT_DISPLAY_REVIEW_SCHEMA,
    EVENT_FILTER_REVIEW_SCHEMA,
    EVIDENCE_DATA_REVIEW_SCHEMA,
    RETAINED_RUNTIME_REVIEW_SCHEMA,
    VISIBLE_BY_REVIEW_SCHEMA,
    INDIVIDUAL_HTML_PUBLICATION_REVIEW_SCHEMA,
    MONTHLY_SIZING_REVIEW_SCHEMA,
    RESEARCH_PROCEDURE_REVIEW_SCHEMA,
    HISTORY_CAPACITY_REVIEW_SCHEMA,
    DIVIDEND_BADGE_REVIEW_SCHEMA,
    DIVIDEND_LABEL_REVIEW_SCHEMA,
    DIVIDEND_PAYMENT_REVIEW_SCHEMA,
    XML_PUBLICATION_REVIEW_SCHEMA,
    EIR_INSTALLATION_REVIEW_SCHEMA,
    RESEARCH_AND_OWNER_AUTH_REVIEW_SCHEMA,
    FUNDAMENTAL_CONTINUATION_REVIEW_SCHEMA, FREE_HISTORY_PARITY_REVIEW_SCHEMA, APPEND_SOURCE_REVIEW_SCHEMA,
    CANDIDATE_CARD_REVIEW_SCHEMA, APPEND_FUNDAMENTAL_RECOVERY_REVIEW_SCHEMA, CAPITAL_CUTOFF_REVIEW_SCHEMA,
    PORTFOLIO_ASSETS_REVIEW_SCHEMA, FUNDAMENTAL_RELIABILITY_REVIEW_SCHEMA, FUNDAMENTAL_COVERAGE_COMPATIBILITY_REVIEW_SCHEMA,
    HISTORY_DISPLAY_REVIEW_SCHEMA,
    STATIC_STOCK_LAYOUT_REVIEW_SCHEMA,
    COMPACT_WATCH_CARDS_REVIEW_SCHEMA,
    LABEL_CONTRAST_REVIEW_SCHEMA,
    VERIFIED_FUNDAMENTAL_ORIGINALS_REVIEW_SCHEMA,
    HOLDING_CARDS_REVIEW_SCHEMA,
    LOADING_PERFORMANCE_REVIEW_SCHEMA,
    ISSUER_DATE_AND_CACHE_NAMES_REVIEW_SCHEMA,
    ANALYSIS_BEFORE_PUBLICATION_REVIEW_SCHEMA,
    FONT_SIZE_REVIEW_SCHEMA,
    DAILY_UI_REVIEW_SCHEMA,
    HELP_INTRO_REVIEW_SCHEMA,
    PURCHASE_REVIEW_SCHEMA,
    CHILD_LOG_REVIEW_SCHEMA,
    PREMIUM_FORMAT_REVIEW_SCHEMA,
    DISCLOSURE_REPAIR_REVIEW_SCHEMA,
    CHRISTMAS_BETA_REVIEW_SCHEMA,
    CHRISTMAS_BETA_EXTENSION_REVIEW_SCHEMA,
    FUJICCO_EVIDENCE_REVIEW_SCHEMA,
    NEXT_SESSION_EXITS_REVIEW_SCHEMA,
    KAKAKU_OFFICIAL_HTML_REVIEW_SCHEMA,
    LATE_NOTIFICATIONS_REVIEW_SCHEMA,
    CARD_DETAILS_REVIEW_SCHEMA,
    SHARED_ORDER_CAP_REVIEW_SCHEMA,
    DEFENSIVE_LIMITS_REVIEW_SCHEMA,
    MEMBER_LINKS_REVIEW_SCHEMA,
    PRICE_LABELS_REVIEW_SCHEMA,
    SCROLL_POSITION_REVIEW_SCHEMA,
    ZERO_UPDATE_NOTIFICATION_REVIEW_SCHEMA,
    HELP_LABEL_REVIEW_SCHEMA,
    PUBLICATION_FIRST_REVIEW_SCHEMA,
    FUNDAMENTAL_BATCH_REVIEW_SCHEMA,
    MEMBER_READY_REVIEW_SCHEMA,
    HOLD_HEADING_REVIEW_SCHEMA,
    SOURCE_BASELINE_REVIEW_SCHEMA,
    SETTLED_HISTORY_REVIEW_SCHEMA,
    CARD_EDITORIAL_REVIEW_SCHEMA,
    PUBLICATION_RECOVERY_REVIEW_SCHEMA,
    CARD_DISPLAY_REVIEW_SCHEMA,
    FUNDAMENTAL_RETENTION_REVIEW_SCHEMA,
    PREMIUM_RUNTIME_REVIEW_SCHEMA,
    PREMIUM_LEGACY_REVIEW_SCHEMA,
    FREE_COMPLETED_ANALYTICS_REVIEW_SCHEMA, SETTLED_PRICE_REVIEW_SCHEMA, APPROVAL_TIMEOUT_REVIEW_SCHEMA,
})
_PURCHASE_LABEL = '<a class="member-purchase" href="/purchase">Premiumのアクセス権を購入する</a>'.encode()
_NEW_PURCHASE_LABEL = '<a class="member-purchase" href="/purchase">Premiumアクセス権を購入する</a>'.encode()
_SUCCESSOR_REVIEW_PATHS = frozenset({
    "weak_early_beta/new_a/member_release_source_review.py",
    "weak_early_beta/new_a/member_ordinary_acceptance.py",
    "tests/test_new_a_member_release_source_review.py",
    "tests/test_new_a_member_ordinary_acceptance.py",
})
_PRESENTATION_SUCCESSOR_PATHS = _SUCCESSOR_REVIEW_PATHS | {PRESENTATION}
_COMPLETED_TIMING_DELTAS = {
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs": (
        (b"date <= terminal && terminal < asOf", b"date <= terminal && terminal <= asOf"),
        (b"terminal < closed && closed < asOf", b"terminal < closed && closed <= asOf"),
    ),
    "weak-early-beta-gate/src/new-a-member-projection.ts": (
        (b"row.completed_on >= row.date && row.completed_on < through",
         b"row.completed_on >= row.date && row.completed_on <= through"),
    ),
    "weak_early_beta/new_a/member_publisher.py": (
        (b'row["date"] <= row["completed_on"] < as_of', b'row["date"] <= row["completed_on"] <= as_of'),
    ),
}
_TIMING_GUIDE = "weak-early-beta-gate/AGENTS.md"
_TIMING_GUIDE_DELTA = (
    b"Build and paginate that view on the server from verified prior-session monitoring closures and settled virtual "
    b"positions. The current session's activity and active monitoring are Premium only, including their API and pagination metadata.",
    b"Build and paginate that view on the server from verified monitoring closures and settled virtual positions "
    b"completed on or before the latest published session. The current session's action cards and active "
    b"monitoring are Premium only, including their API and pagination metadata.",
)
_MEMBER_DASHBOARD_PATHS = {
    PRESENTATION,
    "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "tests/new_a_role_presentation_candidate.test.cjs",
}
_TIMING_SUCCESSOR_PATHS = _SUCCESSOR_REVIEW_PATHS | set(_COMPLETED_TIMING_DELTAS) | _MEMBER_DASHBOARD_PATHS | {
    _TIMING_GUIDE,
    "tests/new_a_member_projection_preparation.test.cjs",
    "tests/new_a_member_projection.test.cjs",
    "tests/test_new_a_member_publisher.py",
}
_FUNDAMENTAL_BASELINE = "161016a13ca09c310fd8d24687743ad90831a8a9"
_FUNDAMENTAL_MIGRATION = "weak-early-beta-gate/member-migrations/0005_new_a_member_fundamental_reports.sql"
_FUNDAMENTAL_PRODUCT_PATHS = frozenset({
    _FUNDAMENTAL_MIGRATION,
    PRESENTATION,
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
    "weak-early-beta-gate/src/new-a-member-projection.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak_early_beta/new_a/fundamentals.py",
    "weak_early_beta/new_a/member_publisher.py",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_projection_preparation.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_fundamentals.py",
    "tests/test_new_a_member_publisher.py",
})
# Exact product blobs reviewed from 94d7474 (server), 23dc91c (daily) and ea85b3a (UI).
# Include the full migration bytes; earlier member migrations may not change.
_FUNDAMENTAL_PRODUCT_SHA256 = "0fa5bc7d4f39a024b0031fdb0613d4630c7082d60f718ec82e8b1a2a94cd2800"
_ROLE_ONLY_BASELINE = "df7210db699677669e0b5c6d3fc2ea941bd37b96"
_ROLE_ONLY_CONFIG_LINE = b'    "CLOUD_MEMBER_VIEW_ENABLED": "true",\n'
_ROLE_ONLY_AUDIENCE_LINE = b'    "CLOUD_MEMBER_AUDIENCE": "role_only",\n'
_TIERED_AUDIENCE_LINE = b'    "CLOUD_MEMBER_AUDIENCE": "tiered",\n'
_ROLE_ONLY_MIGRATION = "weak-early-beta-gate/member-migrations/0006_new_a_role_only_response_observations.sql"
_ROLE_ONLY_PRODUCT_PATHS = frozenset({
    _ROLE_ONLY_MIGRATION,
    "weak-early-beta-gate/AGENTS.md",
    "weak-early-beta-gate/scripts/prepare-new-a-member-stage.mjs",
    "weak-early-beta-gate/scripts/verify-release-config.mjs",
    "weak-early-beta-gate/src/new-a-member-observation.ts",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak-early-beta-gate/src/new-a-role-integration.ts",
    "weak_early_beta/new_a/member_observation_host.py",
    "weak_early_beta/new_a/member_rollout.py",
})
_ROLE_ONLY_TEST_PATHS = frozenset({
    "tests/cloud_release_config.test.cjs",
    "tests/new_a_member_stage_config.test.mjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_facade_candidate.test.cjs",
    "tests/test_new_a_member_observation_host.py",
    "tests/test_new_a_member_rollout.py",
})
_ROLE_ONLY_PRODUCT_SHA256 = "1b64c36fd3f8dca56e204fa3d115219b19bcd3db6060db7053388e481c7bce63"
_JOURNAL_BASELINE = "70d475ad9980bc8d116525c0717e948590624f89"
_JOURNAL_REVIEWED_RUNNER = "853832eabd6a289761080ae0bc54e142d3d8f65f"
_JOURNAL_PRODUCT_PATHS = frozenset({
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "scripts/windows/weak-early-beta-run-journal.mjs",
    "scripts/windows/test-weak-early-beta-daily-runner.mjs",
})
_JOURNAL_PRODUCT_SHA256 = "e7c7307d629e08e67aaca69d2c6b8784c21f87e36ae45225ef39d95ee7861159"
_FUNDAMENTAL_POPUP_BASELINE = "00fab418f14488b3fa2f347213e52d0e8e5e1853"
_FUNDAMENTAL_POPUP_REVIEWED_PATHS = frozenset({
    PRESENTATION,
    "weak-early-beta-gate/scripts/new-a-ui-source/presentation-adapter.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/browser-transport.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-dom.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
})
_FUNDAMENTAL_POPUP_REVIEWED_SHA256 = "d9053b478b5c7b4ce7fbebadcaa338caf142a8b4b1996c7f6a68125508f3a87e"
_FUNDAMENTAL_IMPACT_BASELINE = "c8d76064fa236e2c79801484394ca032c01c994b"
_FUNDAMENTAL_IMPACT_REVIEWED_PATHS = frozenset({
    PRESENTATION,
    "weak-early-beta-gate/scripts/new-a-ui-source/presentation-adapter.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
})
_FUNDAMENTAL_IMPACT_REVIEWED_SHA256 = "e1a500af4f1160265639f5b86a911c1fc3cd19383bd1d08f5fea0e51dcba3904"
_CLOUD_UI_BASELINE = "e063e97722eaa1edc5fdbe7bdb12d079e29603b1"
_CLOUD_UI_ADDITIONS = frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-settings.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/settings-dialog.js",
})
_CLOUD_UI_PRODUCT_PATHS = _CLOUD_UI_ADDITIONS | frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_owner_connection.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/new_a_role_settings_candidate.test.cjs",
    "weak-early-beta-gate/scripts/build-new-a-frame.mjs",
    "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/browser-transport.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-dom.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/history-body.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/patch-legacy-interactions.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/settings-body.html",
})
_CLOUD_UI_PRODUCT_SHA256 = "5915482eefe7eaa5be1240fc42735e747777323462c5ed83635239e9dee3d957"
_CLOUD_UI_POLISH_BASELINE = "17730c08d10455f02c0da57071fec67a1d8eaf92"
_CLOUD_UI_POLISH_PRODUCT_PATHS = frozenset({
    ENTRY,
    PRESENTATION,
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/new_a_role_settings_candidate.test.cjs",
    "weak-early-beta-gate/scripts/build-new-a-frame.mjs",
    "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/settings-dialog.js",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak-early-beta-gate/src/new-a-role-integration.ts",
})
# The entrypoint binds the shared page to the verified owner after the existing owner gate.
_CLOUD_UI_POLISH_ENTRY_SHA256 = "7b467a73aa92f487c4020715b773e35b955d31f51a0dc903ab187590557b9391"
_CLOUD_UI_POLISH_PRODUCT_SHA256 = "c6714194ec123f2f6c262d5638de25d04ce3ea34ec95a10c136ffbbc7f76c479"
_CLOUD_OWNER_REFERENCE_BASELINE = "0c3643c5b3ae513c95818fabc418affd56937d72"
_CLOUD_OWNER_REFERENCE_ADDITIONS = frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/reference-analytics.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs",
    "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak_early_beta/new_a/member_reference_publication.py",
})
_CLOUD_OWNER_REFERENCE_PRODUCT_PATHS = _CLOUD_OWNER_REFERENCE_ADDITIONS | {
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_stage_config.test.mjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_member_publisher.py",
    "weak-early-beta-gate/scripts/build-new-a-frame.mjs",
    "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-dom.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
    "weak-early-beta-gate/scripts/prepare-new-a-member-stage.mjs",
    "weak-early-beta-gate/src/index.ts",
    "weak-early-beta-gate/src/new-a-cloud.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak-early-beta-gate/src/new-a-role-integration.ts",
    "weak_early_beta/new_a/member_publication.py",
}
_CLOUD_OWNER_REFERENCE_REVIEW_PATHS = frozenset({
    "weak_early_beta/new_a/member_ordinary_acceptance.py",
    "weak_early_beta/new_a/member_release_source_review.py",
})
_CLOUD_OWNER_REFERENCE_AUTH_SHA256 = {
    "weak-early-beta-gate/src/index.ts": "feea298e2a0d58ccfdb771ee56ca2980e3cded6a728cc93243bbe570c1cbf8e4",
    "weak-early-beta-gate/src/new-a-cloud.ts": "a75dae1a95b9d1544bf60fb80a237a496d902ad1cf8c3be18102b3fe6defad96",
}
_CLOUD_OWNER_REFERENCE_PRODUCT_SHA256 = "47a5ca746658c3e299642dc8ec4548fa0ab9ce165d350644b35dfa9179e5b284"
_FUNDAMENTAL_INLINE_LINKS_BASELINE = "c6d818555a8124771a08ee71f47ee50a25a4eb9c"
_FUNDAMENTAL_INLINE_LINKS_ADDITIONS = frozenset({"weak-early-beta-gate/scripts/new-a-ui-source/fundamental-text.cjs"})
_FUNDAMENTAL_INLINE_LINKS_PRODUCT_PATHS = _FUNDAMENTAL_INLINE_LINKS_ADDITIONS | {
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_wrangler_response.py",
    "weak-early-beta-gate/scripts/build-new-a-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-dom.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/presentation-adapter.cjs",
    "weak_early_beta/new_a/publisher.py",
}
_FUNDAMENTAL_INLINE_LINKS_PRODUCT_SHA256 = "19dfb11e8f65675fefa6292204b44d7e8f63aab6042bed01d71dcdafcfb45045"
_UNIFIED_MEMBER_UI_BASELINE = "fca0cde2c46411e82a5f0d12064be19396c43432"
_UNIFIED_MEMBER_UI_PRODUCT_PATHS = frozenset({ENTRY, "tests/new_a_member_worker.test.cjs", "weak-early-beta-gate/AGENTS.md"})
_UNIFIED_MEMBER_UI_PRODUCT_SHA256 = "8b644e26f6109a99dc6334065fe054b3313aa6a24857b370825ed8bf2f773cfa"
_UNIFIED_MEMBER_UI_ENTRY_SHA256 = "20b368723cae0de43ce19e4fda894c1e19a037e5d0537aaa520205ff42808d5f"
_LOADING_AND_ZERO_BASELINE = "be45d0fc3fb499af5fc2958295c13ce18f056ad7"
_LOADING_AND_ZERO_PRODUCT_PATHS = frozenset({
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
})
_LOADING_AND_ZERO_PRODUCT_SHA256 = "0a8c28e426a5f20324ae7daf8de4e6ab8757569c0aa54139dffae2076fd9ef42"
_SHARED_DEFAULTS_BASELINE = "7c05fb73f3169822746fbc39a27e987393d4927e"
_SHARED_DEFAULTS_PRODUCT_PATHS = frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_settings_candidate.test.cjs",
    "tests/test_new_a_member_publisher.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
    "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
    "weak-early-beta-gate/src/new-a-member-projection.ts",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-member-storage.ts",
    "weak-early-beta-gate/src/new-a-preferences.ts",
    "weak_early_beta/new_a/member_reference_publication.py",
})
_SHARED_DEFAULTS_PRODUCT_SHA256 = "08dd9366f491e0ba40a907799261b6e43e88e8414e2cc0366932670e3a9ea856"
_ENTRY_NOTICE_BASELINE = "ce6251769a756c3c8903bc1975ca1eea4c98fa84"
_ENTRY_NOTICE_PRODUCT_PATHS = frozenset({
    "tests/test_new_a_connection.py",
    "weak_early_beta/new_a/notifications.py",
})
_ENTRY_NOTICE_PRODUCT_SHA256 = "83013b29f8bb050eed03cae127be2f6ba31b22af4ae963019efbe88575fb17a8"
_FIXED_TRIAL_FEE_PRODUCT_PATHS = _ENTRY_NOTICE_PRODUCT_PATHS | {
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_member_storage.test.cjs",
    "tests/new_a_owner_connection.test.cjs",
    "tests/new_a_role_settings_candidate.test.cjs",
    "tests/test_new_a_member_ordinary_acceptance.py",
    "tests/test_new_a_member_release_source_review.py",
    "tests/test_new_a_release_maintenance.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js",
    "weak-early-beta-gate/src/new-a-member-storage.ts",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/src/new-a-preferences.ts",
    "weak_early_beta/new_a/member_ordinary_acceptance.py",
    "weak_early_beta/new_a/release_maintenance.py",
}
_FIXED_TRIAL_FEE_PRODUCT_SHA256 = "8abcbd6154c76dcd8d34fb683a1aec67d8aa0fcb2bb24105bfde8dd6c2a0d443"
_FIXED_TRIAL_FEE_AUDIT_REPAIR_PATHS = _FIXED_TRIAL_FEE_PRODUCT_PATHS | {
    "tests/test_new_a_continuing_acceptance.py",
    "weak_early_beta/new_a/continuing_acceptance.py",
}
_FIXED_TRIAL_FEE_AUDIT_REPAIR_SHA256 = "3670ea456b0a53c4a9c5d2c9f76844ae4d9d4427e9cba411371ec02dad4bea93"
_FREE_COMPLETED_ANALYTICS_BASELINE = "717eb480e19ad82ed9ca2ae41e6c866a7f418255"
_FREE_COMPLETED_ANALYTICS_CALENDAR = "weak-early-beta-gate/src/new-a-market-calendar.ts"
_FREE_COMPLETED_ANALYTICS_PRODUCT_PATHS = _MEMBER_DASHBOARD_PATHS | {
    _FREE_COMPLETED_ANALYTICS_CALENDAR,
    "weak-early-beta-gate/AGENTS.md",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-member-storage.ts",
    "weak-early-beta-gate/src/new-a-role-integration.ts",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/scripts/verify-release-config.mjs",
    "tests/cloud_bundle_sync.test.cjs",
    "tests/cloud_release_config.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_storage.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_facade_candidate.test.cjs",
    "tests/new_a_role_settings_candidate.test.cjs",
    "tests/new_a_analytics_presets.test.cjs",
}
_FREE_COMPLETED_ANALYTICS_PRODUCT_SHA256 = "0d7bb3d19dcc41f06d0f2c0dff9797607f8690cad188a9cbac706c3096ef7d74"
_SETTLED_PRICE_BASELINE = "ff41f59ee2ad4fcd41c5b0244fe3461164bfbf31"
_SETTLED_PRICE_ADDITIONS = frozenset({
    "tests/test_new_a_missing_quote_decisions.py",
    "tests/test_new_a_settlement_recovery.py",
    "weak_early_beta/new_a/settlement_recovery.py",
})
_SETTLED_PRICE_PRODUCT_PATHS = _SETTLED_PRICE_ADDITIONS | {
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_member_projection_preparation.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/engine/worker-entry.js",
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
    "weak_early_beta/new_a/bundle.py",
    "weak_early_beta/new_a/packet.py",
    "weak_early_beta/new_a/pipeline.py",
    "weak_early_beta/new_a/run.py",
}
_SETTLED_PRICE_PRODUCT_SHA256 = "5d8c394367851f43b35dfc8818ee221843c518a8e94a5ac0cbcd535546807b42"
_APPROVAL_TIMEOUT_BASELINE = "0b756dba967e3a9b96543268a91013d8bcc5f9ff"
_APPROVAL_TIMEOUT_ADDITIONS = frozenset({
    "scripts/windows/cloud-premium-disclosure-audit.mjs",
    "scripts/windows/cloud-premium-references/.gitattributes",
    "scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md",
    "scripts/windows/cloud-premium-references/DISCLOSURE_AUDIT.md",
    "scripts/windows/cloud-premium-references/FUNDAMENTAL_EXAMPLES.md",
    "scripts/windows/cloud-premium-references/PREMIUM_PM_SAVED_PROMPT.txt",
    "scripts/windows/cloud-premium-references/report_quality.md",
    "scripts/windows/premium-disclosure-research/atomic-json.mjs",
    "scripts/windows/premium-disclosure-research/disclosure-audit.mjs",
    "scripts/windows/premium-disclosure-research/disclosure-title.mjs",
    "scripts/windows/premium-disclosure-research/evidence-cache.mjs",
    "scripts/windows/premium-disclosure-research/http-pdf-content-compare.py",
    "scripts/windows/premium-disclosure-research/http-pdf-content-review.mjs",
    "scripts/windows/premium-disclosure-research/issuer-beat-releases.mjs",
    "scripts/windows/premium-disclosure-research/issuer-feed-rows.mjs",
    "scripts/windows/premium-disclosure-research/issuer-http-discovery.mjs",
    "scripts/windows/premium-disclosure-research/issuer-intrance-archive.mjs",
    "scripts/windows/premium-disclosure-research/issuer-ir-record.mjs",
    "scripts/windows/premium-disclosure-research/issuer-nakabayashi-list.mjs",
    "scripts/windows/premium-disclosure-research/issuer-paginated-archives.mjs",
    "scripts/windows/premium-disclosure-research/issuer-softbank-list.mjs",
    "scripts/windows/premium-disclosure-research/pdf-evidence.py",
    "scripts/windows/premium-disclosure-research/research-document.mjs",
    "scripts/windows/test-cloud-premium-disclosure-audit.mjs",
    "tests/test_new_a_approval_git.py",
    "weak_early_beta/new_a/approval_git.py",
})
_APPROVAL_TIMEOUT_PRODUCT_PATHS = _APPROVAL_TIMEOUT_ADDITIONS | {
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/preflight-reconciliation.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-runner.mjs",
    "scripts/windows/test-preflight-reconciliation.mjs",
    "scripts/windows/test-weak-early-beta-point-in-time-post.mjs",
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "weak_early_beta/new_a/continuing_acceptance.py",
    "weak_early_beta/new_a/continuing_transition.py",
    "weak_early_beta/new_a/execution_identity.py",
    "weak_early_beta/scripts/post_historical_snapshot.mjs",
}
_APPROVAL_TIMEOUT_PRODUCT_SHA256 = "557a13502c3d74831c4d47c20bd51a597f3100e276a14daa5d387383ff8277b5"
_PREMIUM_LEGACY_BASELINE = "1d3033f6b4b4ceeb6443d9a4ebef71974524d9cb"
_PREMIUM_LEGACY_ADDITIONS = frozenset({
    "scripts/windows/cloud-premium-references/PREMIUM_LEGACY_WORKER.mjs",
    "scripts/windows/cloud-premium-references/PREMIUM_NO_SEND_PRELOAD.mjs",
    "scripts/windows/cloud-premium-references/AGENTS.md",
})
_PREMIUM_LEGACY_PRODUCT_PATHS = _PREMIUM_LEGACY_ADDITIONS | {
    "weak_early_beta/new_a/AGENTS.md",
    "scripts/windows/weak-early-beta-fundamental-runner.mjs",
    "weak_early_beta/new_a/fundamentals.py",
    "tests/test_new_a_fundamentals.py",
    "scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md",
    "scripts/windows/cloud-premium-references/FUNDAMENTAL_EXAMPLES.md",
    "scripts/windows/cloud-premium-references/PREMIUM_PM_SAVED_PROMPT.txt",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "scripts/windows/test-new-a-runner.mjs",
    "scripts/windows/preflight-reconciliation.mjs",
    "scripts/windows/test-preflight-reconciliation.mjs",
}
_PREMIUM_LEGACY_PRODUCT_SHA256 = "c6e04f5287968184ccd3d25f737d14ce3265542dbfdc1efc12ae1169a11a08f3"
_FUNDAMENTAL_RETENTION_BASELINE = "65ec8d382cc2b200a18a81d2f70130fa277f4b18"
_FUNDAMENTAL_RETENTION_PRODUCT_PATHS = frozenset({
    "weak_early_beta/new_a/fundamentals.py", "weak_early_beta/new_a/cli.py",
    "weak_early_beta/new_a/AGENTS.md", "tests/test_new_a_fundamentals.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js", PRESENTATION,
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "tests/new_a_dashboard_details.test.cjs", "tests/new_a_role_presentation_candidate.test.cjs",
    "weak_early_beta/new_a/notifications.py", "tests/test_new_a_connection.py",
})
_FUNDAMENTAL_RETENTION_PRODUCT_SHA256 = "8cb6a0394a599d8906b533f436b4ea34893c23829cb8bc4e2e6d3908356c1fed"
_PREMIUM_RUNTIME_BASELINE = "ba88d386c111422ae09e203e4f3a6f53dd8806c1"
_PREMIUM_RUNTIME_ADDITIONS = frozenset({
    "scripts/windows/new-a-completed-fundamental-recovery.mjs",
    "scripts/windows/test-new-a-completed-fundamental-recovery.mjs",
    "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
})
_PREMIUM_RUNTIME_PRODUCT_PATHS = _PREMIUM_RUNTIME_ADDITIONS | {
    "scripts/windows/new-a-fundamental-stage.mjs", "scripts/windows/test-new-a-fundamental-stage.mjs",
    "weak_early_beta/new_a/fundamentals.py", "tests/test_new_a_fundamentals.py", "weak_early_beta/new_a/AGENTS.md",
    "weak_early_beta/new_a/notifications.py", "tests/test_new_a_connection.py",
    "scripts/windows/cloud-premium-references/AGENTS.md",
}
_PREMIUM_RUNTIME_PRODUCT_SHA256 = "deeb6ebf5181f49948917450a2d24dc854408a176f05e62896eb71268c03f646"
_CARD_DISPLAY_BASELINE = "7bb9daec4cf5a5697045854ee840bb5a48eb7db2"
_CARD_DISPLAY_PRODUCT_PATHS = frozenset({
    PRESENTATION, "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html", "weak-early-beta-gate/AGENTS.md",
    "tests/new_a_role_presentation_candidate.test.cjs",
})
_CARD_DISPLAY_PRODUCT_SHA256 = "89ca8793f2d15c701e33899267dbdb2b7193e9bba9a76b59e8aab3329a2eb5dd"
_PUBLICATION_RECOVERY_BASELINE = "1d9803f7169a1e82529a13677a72ea0599dd42af"
_PUBLICATION_RECOVERY_PRODUCT_PATHS = frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/AGENTS.md", "tests/new_a_member_consistency.test.cjs",
    "weak_early_beta/new_a/publisher.py", "weak_early_beta/new_a/member_publisher.py",
    "weak_early_beta/new_a/notifications.py", "weak_early_beta/new_a/AGENTS.md",
    "tests/test_new_a_wrangler_response.py", "tests/test_new_a_member_publisher.py", "tests/test_new_a_connection.py",
})
_PUBLICATION_RECOVERY_PRODUCT_SHA256 = "2dfb9b1255e243b0281e405d0ad80d935b0f1b5eaa8626901561384c766069fe"
_HOLD_HEADING_BASELINE = "a3762af0017eb9ee03c95d53a21fc5e60a44f728"
_MEMBER_READY_BASELINE = "3c589967ae782a9834f992fb2dd041307f37e156"
_MEMBER_READY_PRODUCT_PATHS = frozenset({
    'weak-early-beta-gate/AGENTS.md',
    'weak-early-beta-gate/src/new-a-member-current.ts',
    'weak-early-beta-gate/src/new-a-member-projection.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak_early_beta/new_a/member_publisher.py',
    'tests/new_a_member_current.test.cjs',
    'tests/new_a_member_worker.test.cjs',
})
_MEMBER_READY_PRODUCT_SHA256 = '2fb177b5c12055f3975fcc2d45318ec23f63df033376e8b19d1e2812d87f440d'
_FUNDAMENTAL_CONTINUATION_BASELINE = "b8757da8834b5aef7769511a8f485a231ba0279f"
_FUNDAMENTAL_CONTINUATION_PRODUCT_PATHS = frozenset({'.gitattributes', 'scripts/windows/cloud-premium-references/verified-untimed-disclosures.json', 'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs', 'scripts/windows/test-new-a-fundamental-stage.mjs', 'weak_early_beta/new_a/AGENTS.md', 'tests/cloud_bundle_sync.test.cjs', 'scripts/windows/new-a-fundamental-stage.mjs', 'scripts/windows/cloud-premium-references/COPY_MANIFEST.json', 'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md', 'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html'})
_FUNDAMENTAL_CONTINUATION_PRODUCT_SHA256 = "5a54fab4f60aff295b6d53ca75e4cbe55109810cfad5110246b843dc9f868127"
_HELP_LABEL_BASELINE = "94b3b19fb952d054b9caa0a783f0b268dde3aff0"
_HELP_LABEL_PRODUCT_PATHS = frozenset({'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html'})
_HELP_LABEL_PRODUCT_SHA256 = "8cdc15f3bcd36285c7b90dd7ca50de81766a4849608b3d42191bfd700262ba88"
_PUBLICATION_FIRST_BASELINE = "a993db6d5cab8f9f907a36fdf0767d9fa8189602"
_PUBLICATION_FIRST_PRODUCT_PATHS = frozenset({
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "scripts/windows/test-new-a-runner.mjs",
    "scripts/windows/AGENTS.md",
})
_PUBLICATION_FIRST_PRODUCT_SHA256 = "d199ea8c8a3eddbb245b611a210993371c954ea12180fe99fe76a98d2b5326f4"
_FUNDAMENTAL_BATCH_BASELINE = "a3a3896e11152e3d07555df8e5eef29c8231ce21"
_FUNDAMENTAL_BATCH_PRODUCT_PATHS = frozenset({
    "scripts/windows/cloud-premium-references/AGENTS.md",
    "scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md",
    "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
    "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
})
_FUNDAMENTAL_BATCH_PRODUCT_SHA256 = "080d5a4790e0dff34eaef7554400d75497ec43112d8e028f8f53da5c44232ba3"
_FUNDAMENTAL_BATCH_ENTRY_PRODUCT_PATHS = _FUNDAMENTAL_BATCH_PRODUCT_PATHS | frozenset({
    'weak-early-beta-gate/package.json',
    'weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs',
    'weak_early_beta/new_a/notifications.py',
    'weak_early_beta/new_a/AGENTS.md',
    'tests/new_a_entry_plan.test.cjs',
    'tests/new_a_dashboard_details.test.cjs',
    'tests/test_new_a_connection.py',
})
_FUNDAMENTAL_BATCH_ENTRY_ADDITIONS = frozenset({
    'weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs', 'tests/new_a_entry_plan.test.cjs',
})
_FUNDAMENTAL_BATCH_ENTRY_PRODUCT_SHA256 = 'd2cba522ed2166dbef632d0bd3d467ad211338db5610d1d0d56f5249b8d3a5a1'
_HOLD_HEADING_PRODUCT_PATHS = frozenset({'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js', 'tests/new_a_member_consistency.test.cjs'})
_HOLD_HEADING_PRODUCT_SHA256 = '39b00c7ae2e494eb76dcbb00d10f44435bb213737b517d2a9909666c9c79707a'
_SOURCE_BASELINE_BASELINE = "c88e8b0a67ac53579fbac54de8c7778f92467cd8"
_SOURCE_BASELINE_PRODUCT_PATHS = frozenset({'weak_early_beta/restrictions.py', 'weak_early_beta/new_a/source_baseline.py', 'weak_early_beta/new_a/AGENTS.md', 'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js', 'tests/cloud_bundle_sync.test.cjs', 'tests/new_a_owner_connection.test.cjs', 'weak_early_beta/new_a/bundle.py', 'weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs', 'weak_early_beta/new_a/run.py', 'weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs', 'weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js', 'weak_early_beta/new_a/cli.py', 'tests/test_new_a_source_baseline.py', 'tests/new_a_analytics_presets.test.cjs', 'weak_early_beta/new_a/source.py', 'weak-early-beta-gate/scripts/new-a-ui-source/frame.html', '.github/workflows/weak-early-beta-reliability.yml', 'weak_early_beta/new_a/restriction_exits.py', 'weak_early_beta/new_a/packet.py', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js'})
_SOURCE_BASELINE_ADDITIONS = frozenset({"tests/test_new_a_source_baseline.py","weak_early_beta/new_a/source_baseline.py","weak_early_beta/new_a/restriction_exits.py"})
_SOURCE_BASELINE_PRODUCT_SHA256 = '67fac1a01609bd435c335d8abe75ea6945da51369d4cdaca3f36d50ad43d76eb'
_SETTLED_HISTORY_BASELINE = "64133edb54590309e20a964dc58dbb48d35a6ac3"
_SETTLED_HISTORY_PRODUCT_PATHS = frozenset({'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js', 'tests/new_a_member_consistency.test.cjs', 'tests/new_a_role_presentation_candidate.test.cjs', 'weak-early-beta-gate/AGENTS.md', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js'})
_SETTLED_HISTORY_PRODUCT_SHA256 = "b7e740cd566ec540b083d6d8d8203e9781db797a8293c5d586889ea2f9bd01a2"
_CARD_EDITORIAL_BASELINE = "c1cf2ec7f9067d765a0377bcde7eead02499456a"
_CARD_EDITORIAL_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/AGENTS.md',
    'scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md',
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs',
    'scripts/windows/cloud-premium-references/PREMIUM_PM_SAVED_PROMPT.txt',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/verified-untimed-disclosures.json',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'tests/new_a_role_presentation_candidate.test.cjs',
    'tests/test_new_a_fundamental_corrections.py',
    'weak-early-beta-gate/AGENTS.md',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak_early_beta/new_a/AGENTS.md',
    'weak_early_beta/new_a/cli.py',
    'weak_early_beta/new_a/fundamental_corrections.py',
    'weak_early_beta/new_a/fundamentals.py',
})
_CARD_EDITORIAL_ADDITIONS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/verified-untimed-disclosures.json',
    'tests/test_new_a_fundamental_corrections.py',
    'weak_early_beta/new_a/fundamental_corrections.py',
})
_CARD_EDITORIAL_PRODUCT_SHA256 = "a1a6b7db1faa1ecf32fe0dac541aecd932e9cea1fd39b96b4d3a29780423523a"
_ROLE_ONLY_SUCCESSOR_SCHEMAS = frozenset({
    CLOUD_UI_REVIEW_SCHEMA, CLOUD_UI_POLISH_REVIEW_SCHEMA, CLOUD_OWNER_REFERENCE_REVIEW_SCHEMA,
    FUNDAMENTAL_INLINE_LINKS_REVIEW_SCHEMA, UNIFIED_MEMBER_UI_REVIEW_SCHEMA, LOADING_AND_ZERO_REVIEW_SCHEMA,
    SHARED_DEFAULTS_REVIEW_SCHEMA, ENTRY_NOTICE_REVIEW_SCHEMA, FIXED_TRIAL_FEE_REVIEW_SCHEMA,
    ROLE_ONLY_REVIEW_SCHEMA, JOURNAL_REVIEW_SCHEMA, FUNDAMENTAL_POPUP_REVIEW_SCHEMA, FUNDAMENTAL_IMPACT_REVIEW_SCHEMA,
})
MEMBER_BINDING = {
    "binding": "CLOUD_MEMBER_DB",
    "database_name": "tentei-cloud-member-view",
    "database_id": "72edf9bf-b033-463b-a053-ff259db17cb5",
    "remote": False,
    "migrations_dir": "member-migrations",
}


def git(repo, *args):
    return approval_git(repo, *args)


def unique_replace(data, old, new):
    if data.count(old) != 1:
        raise ValueError("Accepted owner entrypoint contract differs")
    return data.replace(old, new)


def _successor_paths(repo, baseline, candidate, *, allowed_additions=()):
    raw = git(repo, *path_delta(baseline, candidate))
    records = raw.split(b"\0")[:-1]
    paths = set()
    for metadata, path in zip(records[::2], records[1::2], strict=True):
        name = path.decode("utf-8")
        fields = metadata.split()
        if len(fields) != 5:
            raise ValueError("Member successor changes an existing file mode or inventory")
        regular_edit = fields[:2] == [b":100644", b"100644"] and fields[-1] == b"M"
        approved_addition = (name in allowed_additions and fields[:2] == [b":000000", b"100644"]
                             and fields[2] == b"0" * 40 and fields[-1] == b"A")
        if not regular_edit and not approved_addition:
            raise ValueError("Member successor changes an existing file mode or inventory")
        paths.add(name)
    return paths


def _check_presentation_successor(repo, baseline, candidate, paths):
    if not paths <= _PRESENTATION_SUCCESSOR_PATHS:
        raise ValueError("Presentation successor changes paths outside the purchase-label scope")

    former = git(repo, "show", f"{baseline}:{PRESENTATION}")
    proposed = git(repo, "show", f"{candidate}:{PRESENTATION}")
    if former.count(_PURCHASE_LABEL) != 1 or proposed != former.replace(_PURCHASE_LABEL, _NEW_PURCHASE_LABEL):
        raise ValueError("Presentation successor changes more than the approved purchase label")


def _check_completed_timing_successor(repo, baseline, candidate, paths):
    if not _COMPLETED_TIMING_DELTAS.keys() <= paths or not paths <= _TIMING_SUCCESSOR_PATHS:
        raise ValueError("Completed-history successor differs from the approved source scope")
    if git(repo, "show", f"{baseline}:{PRESENTATION}").count(_NEW_PURCHASE_LABEL) != 1:
        raise ValueError("Completed-history successor requires the approved member purchase label")
    if PRESENTATION in paths and git(repo, "show", f"{candidate}:{PRESENTATION}").count(_NEW_PURCHASE_LABEL) != 1:
        raise ValueError("Member dashboard changes the approved purchase link or label")
    deltas = dict(_COMPLETED_TIMING_DELTAS)
    if _TIMING_GUIDE in paths:
        deltas[_TIMING_GUIDE] = (_TIMING_GUIDE_DELTA,)
    for path, replacements in deltas.items():
        expected = git(repo, "show", f"{baseline}:{path}")
        for former, inclusive in replacements:
            if expected.count(former) != 1:
                raise ValueError("Approved completed-history cutoff contract differs")
            expected = expected.replace(former, inclusive)
        if git(repo, "show", f"{candidate}:{path}") != expected:
            raise ValueError("Completed-history successor changes more than the inclusive cutoff")


def _check_fundamental_successor(repo, candidate, paths):
    if paths != _FUNDAMENTAL_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
        raise ValueError("Fundamental successor differs from the exact reviewed source scope")
    if _product_digest(repo, candidate, _FUNDAMENTAL_PRODUCT_PATHS) != _FUNDAMENTAL_PRODUCT_SHA256:
        raise ValueError("Fundamental successor differs from the reviewed product or migration bytes")


def _product_digest(repo, candidate, paths):
    checked = hashlib.sha256()
    for path in sorted(paths):
        checked.update(path.encode() + b"\0")
        checked.update(hashlib.sha256(git(repo, "show", f"{candidate}:{path}")).digest())
    return checked.hexdigest()


def _check_role_only_successor(repo, candidate, paths):
    required = _ROLE_ONLY_PRODUCT_PATHS | {CONFIG}
    if not required <= paths or not paths <= required | _ROLE_ONLY_TEST_PATHS | _SUCCESSOR_REVIEW_PATHS:
        raise ValueError("Role-only successor differs from the exact reviewed source scope")
    if _product_digest(repo, candidate, _ROLE_ONLY_PRODUCT_PATHS) != _ROLE_ONLY_PRODUCT_SHA256:
        raise ValueError("Role-only successor differs from the reviewed access or observation bytes")



_FREE_HISTORY_PARITY_BASELINE = "e63c93847c23fdd949a46a0d68e7277545c4ca07"
_FREE_HISTORY_PARITY_PRODUCT_PATHS = frozenset({
    'tests/test_new_a_native_recovery.py',
    'tests/test_weak_early_beta_retained_off_session_actions.py',
    'weak_early_beta/new_a/native_recovery.py',
    'weak_early_beta/new_a/source.py',
    'weak_early_beta/reviewed_off_session_actions.py',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_role_presentation_candidate.test.cjs',
    'tests/test_new_a_member_publisher.py',
    'weak-early-beta-gate/AGENTS.md',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs',
    'weak-early-beta-gate/src/new-a-completed-history.ts',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak-early-beta-gate/src/new-a-member-services.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak_early_beta/new_a/member_reference_publication.py',
})
_FREE_HISTORY_PARITY_PRODUCT_SHA256 = "bc48f7dc3e25a8f651402cc3e247a43f6b79a8a4130ded1d88a939d34c30f1f9"
_APPEND_SOURCE_BASELINE = "19425cf6f97ec9844461a1ddc280fd00597112c1"
_APPEND_SOURCE_ADDITIONS = frozenset({"weak_early_beta/new_a/append_source.py", "tests/test_new_a_append_source.py"})
_APPEND_SOURCE_PRODUCT_PATHS = _APPEND_SOURCE_ADDITIONS | frozenset({
    "weak_early_beta/new_a/source.py", "weak_early_beta/corporate_actions.py",
    "weak_early_beta/restrictions.py", "weak_early_beta/new_a/AGENTS.md",
    "tests/test_weak_early_beta_delistings.py",
    "weak_early_beta/new_a/pipeline.py", "weak_early_beta/new_a/run.py",
    "tests/test_new_a_connection.py",
})
_APPEND_SOURCE_PRODUCT_SHA256 = "9958319db8b37fa4af676e13b69c6b79664d09cd3c3f82ea950d87b77060165a"

_CANDIDATE_CARD_BASELINE = "9a17527e92dc8c5822e716b8ac6dea7f9d4bf3d5"
_CANDIDATE_CARD_PRODUCT_PATHS = frozenset({
    "tests/new_a_member_consistency.test.cjs", "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_connection.py",
    "weak-early-beta-gate/AGENTS.md",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html", "weak_early_beta/new_a/notifications.py",
})
_CANDIDATE_CARD_PRODUCT_SHA256 = "fcce2533491952a283363d989f204736eb6873d8d5fa69ff2c9d5e7c61a6bacc"

_APPEND_FUNDAMENTAL_RECOVERY_BASELINE = "3aba0f3544e49ec10020313b18fc1ac5d6081a8e"
_APPEND_FUNDAMENTAL_RECOVERY_ADDITIONS = frozenset({
    "weak_early_beta/new_a/fundamental_append_recovery.py",
    "tests/test_new_a_append_fundamental_recovery.py",
})
_APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_PATHS = _APPEND_FUNDAMENTAL_RECOVERY_ADDITIONS | frozenset({
    "scripts/windows/new-a-completed-fundamental-recovery.mjs",
    "scripts/windows/test-new-a-completed-fundamental-recovery.mjs",
    "weak_early_beta/new_a/fundamentals.py", "weak_early_beta/new_a/AGENTS.md",
})
_APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_SHA256 = "ed42358030ccebd414476f067793f70ac4b516202686201f8a6b2b1aba5567cc"

_CAPITAL_CUTOFF_BASELINE = "86e8ccc13ad753895e7ed00e73a1a514a2b45d47"
_CAPITAL_CUTOFF_ADDITIONS = frozenset({
    "scripts/windows/cloud-premium-references/browser-source-readback.mjs",
})
_CAPITAL_CUTOFF_PRODUCT_PATHS = frozenset({
    "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
    "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
    "scripts/windows/cloud-premium-references/browser-source-readback.mjs",
    "scripts/windows/cloud-premium-references/verified-untimed-disclosures.json",
    "scripts/windows/new-a-completed-fundamental-recovery.mjs",
    "scripts/windows/test-new-a-completed-fundamental-recovery.mjs",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
})
_CAPITAL_CUTOFF_PRODUCT_SHA256 = '2f8ee53404e4ab24baa501ea688b6989b14cd0018b13cce772b3938a83ff2a9d'

_PORTFOLIO_ASSETS_BASELINE = "d012584d8d65542d30cbcc2c6677f01757b9738a"
_PORTFOLIO_ASSETS_ADDITIONS = frozenset({
    "tests/new_a_portfolio_assets.test.cjs",
    "tests/test_new_a_notification_assets.py",
})
_PORTFOLIO_ASSETS_PRODUCT_PATHS = _PORTFOLIO_ASSETS_ADDITIONS | frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs",
    "weak-early-beta-gate/package.json",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak_early_beta/new_a/member_reference_publication.py",
    "tests/new_a_member_worker.test.cjs",
    "tests/test_new_a_member_publisher.py",
    "weak_early_beta/new_a/notifications.py",
})
# Pin the independently reviewed product bytes in a subsequent commit.
_PORTFOLIO_ASSETS_PRODUCT_SHA256 = "b14ed4733f94716cd8a0265a3651f677c41adddcb8b8f3e3e3d4477b28e36b1d"

# Final product paths and bytes must be independently reviewed before selection.
_FUNDAMENTAL_RELIABILITY_BASELINE = "001830228b0cb2a83e623a6d8ab1aff3171843d4"
_FUNDAMENTAL_RELIABILITY_ADDITIONS = frozenset({
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/task-entry-arbitration.mjs',
    'scripts/windows/test-new-a-fundamental-backlog-recovery.mjs',
    'tests/test_new_a_fundamental_backlog.py',
    'weak_early_beta/new_a/fundamental_backlog.py',
})
_FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/AGENTS.md',
    'scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md',
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/task-entry-arbitration.mjs',
    'scripts/windows/test-new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'scripts/windows/test-new-a-runner.mjs',
    'scripts/windows/weak-early-beta-daily-runner.mjs',
    'scripts/windows/weak-early-beta-fundamental-runner.mjs',
    'scripts/windows/weak-early-beta-launch-preflight.mjs',
    'scripts/windows/weak-early-beta-task-entry.mjs',
    'tests/test_new_a_fundamental_backlog.py',
    'weak_early_beta/new_a/AGENTS.md',
    'weak_early_beta/new_a/fundamental_backlog.py',
})
_FUNDAMENTAL_RELIABILITY_PRODUCT_SHA256 = 'f25fd8be2cadb8ee101be43a410e33ddf5ce9b0f61b0a68ed04b51a808a0140a'


_FUNDAMENTAL_COVERAGE_COMPATIBILITY_BASELINE = "80cce7d4628f8d4d72956f82ab8e05366437e8c9"
_FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS = frozenset({
    "weak_early_beta/new_a/fundamental_backlog.py",
    "tests/test_new_a_fundamental_backlog.py",
})
_FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_SHA256 = 'a0ce45776dd67df1172f368ec4f6433d8743bccc916b7ade70675347e5f04dc3'


_HISTORY_DISPLAY_BASELINE = "b2da96149452ad709d95670735900ef5c94bd574"
_HISTORY_DISPLAY_PRODUCT_PATHS = frozenset({
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_member_publisher.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak_early_beta/new_a/AGENTS.md",
    "weak_early_beta/new_a/member_reference_publication.py",
})
_HISTORY_DISPLAY_PRODUCT_SHA256 = "6906bac0f0bbec5e0ec16b36126a242987224e85440d20635817dbd9843354ea"


_STATIC_STOCK_LAYOUT_BASELINE = "84850182291157db38efffeed9f4e4cde82499b7"
_STATIC_STOCK_LAYOUT_PRODUCT_PATHS = frozenset({
    "tests/new_a_role_presentation_candidate.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
})
# Pin only the independent review of the final static product commit.
_STATIC_STOCK_LAYOUT_PRODUCT_SHA256 = "b5a65d9d0eb305f65c137916ed5fe7eb60b89860f5f0033763ff49479b10ce55"


_COMPACT_WATCH_CARDS_BASELINE = "828ada08ddb07344adbf34f8876a9336da5401e0"
_COMPACT_WATCH_CARDS_PRODUCT_PATHS = frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
})
# Fail closed until the independently reviewed final presentation bytes are pinned.
_COMPACT_WATCH_CARDS_PRODUCT_SHA256 = '558dcfd6ff889c4e25c53b5a121e668ae88011eba48d2e3e9d9c8ef151c2dda8'


_LABEL_CONTRAST_BASELINE = "d26960b9322ab5a425bdd0fa1628a8f0e533c13f"
_LABEL_CONTRAST_PRODUCT_PATHS = frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
})
# Fail closed until the independently reviewed final CSS bytes are pinned.
_LABEL_CONTRAST_PRODUCT_SHA256 = '1c874d12e49258c2c38f06dd3c8a78c5a00a135446294d6a303765ccf5e39a7e'


_VERIFIED_FUNDAMENTAL_ORIGINALS_BASELINE = "5440e30304509bc7d7ad78a9f00fdbc01b7a47f4"
_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS = frozenset({
    "scripts/windows/AGENTS.md",
    "scripts/windows/cloud-premium-references/AGENTS.md",
    "scripts/windows/cloud-premium-references/AUTOMATION_PROMPT.md",
    "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
    "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
    "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/new-a-task-route.cjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-runner.mjs",
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "tests/cloud_bundle_sync.test.cjs",
    "tests/test_new_a_connection.py",
    "tests/test_new_a_delayed_recovery.py",
    "tests/test_new_a_fundamental_mixed_origin.py",
    "tests/test_new_a_notification_fundamentals.py",
    "weak_early_beta/new_a/AGENTS.md",
    "weak_early_beta/new_a/fundamental_backlog.py",
    "weak_early_beta/new_a/fundamental_mixed_origin.py",
    "weak_early_beta/new_a/notification_fundamentals.py",
    "weak_early_beta/new_a/notifications.py",
})
_VERIFIED_FUNDAMENTAL_ORIGINALS_ADDITIONS = frozenset({
    "tests/test_new_a_fundamental_mixed_origin.py",
    "tests/test_new_a_notification_fundamentals.py",
    "weak_early_beta/new_a/fundamental_mixed_origin.py",
    "weak_early_beta/new_a/notification_fundamentals.py",
})
_VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256 = '0ac397911e2d18b2964631134a86c9d2e5452fd276ab9a208b845c151bf207b1'


_HOLDING_CARDS_BASELINE = "c582189d74a5b916ee297c4a8af458ec4d1c5963"
_HOLDING_CARDS_PRODUCT_PATHS = frozenset({
    "scripts/windows/test-weak-early-beta-daily-runner.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
})
_HOLDING_CARDS_PRODUCT_SHA256 = "96ec1232d2cab48a5e13c29fbb58c0dd882cf0b11f508f546f9d0eac8240c0f7"

_LOADING_PERFORMANCE_BASELINE = "4b6ce15f654e53b907a7ab340ed9025bf69e731d"
_LOADING_PERFORMANCE_PRODUCT_PATHS = frozenset({
    'tests/cloud_bundle_sync.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_current.test.cjs',
    'weak-early-beta-gate/AGENTS.md',
    'weak-early-beta-gate/scripts/build-new-a-member-frame.mjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/src/new-a-member-current.ts',
})
_LOADING_PERFORMANCE_PRODUCT_SHA256 = '2c15c48a5362bdd07286192c3011fa2fbeb50d4f31cdb2c5642182860d52dd5b'


_ISSUER_DATE_AND_CACHE_NAMES_BASELINE = "0c059d12cfe61bd33706d8a0d5d96196311b0f88"
_ISSUER_DATE_AND_CACHE_NAMES_ADDITIONS = frozenset({
    "scripts/windows/test-issuer-date-evidence.mjs",
    "weak_early_beta/new_a/fundamental_publication_origin.py",
    "tests/test_new_a_fundamental_publication_origin.py",
})
_ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/test-issuer-date-evidence.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'scripts/windows/test-new-a-runner.mjs',
    'scripts/windows/weak-early-beta-daily-runner.mjs',
    'tests/test_new_a_fixed_source_recovery.py',
    'tests/test_new_a_fundamental_publication_origin.py',
    'weak_early_beta/new_a/fundamental_backlog.py',
    'weak_early_beta/new_a/fundamental_publication_origin.py',
})
_ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256 = "96a5f8d50925f6e927c06006c46b394a526cafcf80ab602119581b9e58ce19d2"

_ANALYSIS_BEFORE_PUBLICATION_BASELINE = "15c128093039cc0bc0370a62dcb016164d649b45"
_ANALYSIS_BEFORE_PUBLICATION_ADDITIONS = frozenset({
    "scripts/windows/new-a-unpublished-fundamental-recovery.mjs",
    "scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs",
    "tests/test_new_a_fundamental_unpublished_origin.py",
    "tests/test_new_a_unpublished_delivery.py",
    "weak_early_beta/new_a/fundamental_unpublished_delivery.py",
    "weak_early_beta/new_a/fundamental_unpublished_origin.py",
})
_ANALYSIS_BEFORE_PUBLICATION_PRODUCT_PATHS = frozenset(['.github/workflows/weak-early-beta-reliability.yml', 'scripts/windows/AGENTS.md', 'scripts/windows/new-a-fundamental-backlog-recovery.mjs', 'scripts/windows/new-a-task-route.cjs', 'scripts/windows/new-a-unpublished-fundamental-recovery.mjs', 'scripts/windows/test-new-a-runner.mjs', 'scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs', 'scripts/windows/weak-early-beta-daily-runner.mjs', 'scripts/windows/weak-early-beta-task-entry.mjs', 'tests/new_a_member_consistency.test.cjs', 'tests/new_a_role_presentation_candidate.test.cjs', 'tests/test_new_a_connection.py', 'tests/test_new_a_delayed_recovery.py', 'tests/test_new_a_fundamental_publication_origin.py', 'tests/test_new_a_fundamental_unpublished_origin.py', 'tests/test_new_a_fundamentals.py', 'tests/test_new_a_notification_assets.py', 'tests/test_new_a_unpublished_delivery.py', 'tests/test_new_a_wrangler_response.py', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js', 'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js', 'weak-early-beta-gate/scripts/new-a-ui-source/frame.html', 'weak_early_beta/new_a/AGENTS.md', 'weak_early_beta/new_a/cli.py', 'weak_early_beta/new_a/fundamental_backlog.py', 'weak_early_beta/new_a/fundamental_unpublished_delivery.py', 'weak_early_beta/new_a/fundamental_unpublished_origin.py', 'weak_early_beta/new_a/fundamentals.py', 'weak_early_beta/new_a/notifications.py', 'weak_early_beta/new_a/publisher.py'])
_ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256 = '1ed62f42c91502f671049d2637b99ce6cb617c613e2fac5af6d3cd1306e8199a'



_FONT_SIZE_BASELINE = 'cb767655cea615feece74e041859fa0465c6fc6b'
_FONT_SIZE_PRODUCT_PATHS = frozenset({
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_role_settings_candidate.test.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/src/new-a-preferences.ts',
})
_FONT_SIZE_PRODUCT_SHA256 = '0cfb36e0a2e00375bd3c1ad4b11f1d6d2bce3a270587e29941d33ba6abdae5ac'


_DAILY_UI_BASELINE = '4dbbe0f29eb33753b53513d66f9fac4f8cd2aa06'
_DAILY_UI_ADDITIONS = frozenset({'weak-early-beta-gate/scripts/require-cloud-regression.mjs'})
_DAILY_UI_PRODUCT_PATHS = frozenset({
    '.github/workflows/weak-early-beta-reliability.yml',
    '.github/workflows/weak-early-beta-report-deploy.yml',
    'tests/cloud_release_config.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_role_presentation_candidate.test.cjs',
    'tests/new_a_role_settings_candidate.test.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/require-cloud-regression.mjs',
    'weak-early-beta-gate/src/new-a-member-services.ts',
})
_DAILY_UI_PRODUCT_SHA256 = '05e7c26852879bed6dd66dc18d9cb018b12f8227250e01590694081bfec75879'


_HELP_INTRO_BASELINE = '5d533b36517f320640afe0b6f4eb7b58051396aa'
_HELP_INTRO_PRODUCT_PATHS = frozenset({
    'tests/cloud_bundle_sync.test.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html',
})
_HELP_INTRO_PRODUCT_SHA256 = '56369c54623948f2e9ad1ac53ad4227b68068b72ea6945d3fa39f1a338a3a702'


_PURCHASE_BASELINE = '27941562183de19a6da307f4f300898a3fbc9f20'
_PURCHASE_PRODUCT_PATHS = frozenset({
    'tests/new_a_role_presentation_candidate.test.cjs',
    'weak-early-beta-gate/scripts/build-new-a-member-frame.mjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
})
_PURCHASE_PRODUCT_SHA256 = '8dfcc30d6d4a92e574c02ce604dac9e992dfd47bf4b08f61b1a645bb9ab295a8'


_CHILD_LOG_BASELINE = "40b6500f4f81410421225a693b1c43fe5c82852a"
_CHILD_LOG_PRODUCT_PATHS = frozenset({
    "scripts/windows/test-new-a-runner.mjs",
    "scripts/windows/test-weak-early-beta-daily-runner.mjs",
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "tests/test_new_a_member_publisher.py",
    "weak_early_beta/new_a/member_publication.py",
})
_CHILD_LOG_PRODUCT_SHA256 = "165293ed778281dd4cdc26d804af9c0ffffe79d5ffe3ae8e585e510f540a05d6"


_PREMIUM_FORMAT_BASELINE = "5a63a626d4484f6831a198fde0bbb92426fd4c6d"
_PREMIUM_FORMAT_ADDITIONS = frozenset({"scripts/windows/new-a-premium-format.mjs"})
_PREMIUM_FORMAT_PRODUCT_PATHS = _PREMIUM_FORMAT_ADDITIONS | frozenset({
    "scripts/windows/AGENTS.md",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
})
_PREMIUM_FORMAT_PRODUCT_SHA256 = "2632723e41473602d3487249b9628bee2b882d906002eb9ee3f769327ab20637"


_DISCLOSURE_REPAIR_BASELINE = "284ae5b066cd88d9cf77af052d40ff14e600738a"
_DISCLOSURE_REPAIR_ADDITIONS = frozenset({
    "scripts/windows/new-a-filing-evidence.mjs",
    "scripts/windows/new-a-repair-progress.mjs",
    "scripts/windows/test-new-a-filing-evidence.mjs",
    "scripts/windows/test-new-a-repair-progress.mjs",
})
_DISCLOSURE_REPAIR_PRODUCT_PATHS = _DISCLOSURE_REPAIR_ADDITIONS | frozenset({
    ".github/workflows/weak-early-beta-reliability.yml",
    "scripts/windows/AGENTS.md",
    "scripts/windows/cloud-premium-references/AGENTS.md",
    "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
    "scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
    "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
    "scripts/windows/cloud-premium-references/verified-untimed-disclosures.json",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/new-a-unpublished-fundamental-recovery.mjs",
    "scripts/windows/test-issuer-date-evidence.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs",
    "tests/test_new_a_cloud_worker_release_readback.py",
    "tests/test_new_a_unpublished_delivery.py",
    "weak_early_beta/new_a/cloud_worker_release_readback.py",
    "weak_early_beta/new_a/fundamental_unpublished_delivery.py",
})
_DISCLOSURE_REPAIR_PRODUCT_SHA256 = "1de21e228f94514f1ed3875ac980bc71c60cb57b8da8cb080e7ec0027ef24c0a"


_CHRISTMAS_BETA_BASELINE = '837279ff92ac45823f212333d35ff927e75e52ed'
_CHRISTMAS_BETA_PRODUCT_PATHS = frozenset({
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_role_facade_candidate.test.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/src/new-a-member-release.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
})
_CHRISTMAS_BETA_PRODUCT_SHA256 = '5ce6fe1822ef5a1ce380671065da6d3a7130b1e038d6be4265e03ea0ca1bba5a'


_CHRISTMAS_BETA_EXTENSION_BASELINE = "9c4712cf7aef1d35b7bb8e2b55d7f5f641c84fc7"
_CHRISTMAS_BETA_EXTENSION_PRODUCT_PATHS = frozenset({
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_facade_candidate.test.cjs",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
})
_CHRISTMAS_BETA_EXTENSION_PRODUCT_SHA256 = "4b06bb528bbd24e9d806543f1361054aaffe8b634c5d5d9a72b011b840936041"


_FUJICCO_EVIDENCE_BASELINE = "0f60fb2dd89372b020e7526af48ff8cdb20f6b33"
_FUJICCO_EVIDENCE_PRODUCT_PATHS = frozenset({
    "scripts/windows/cloud-premium-references/AGENTS.md",
    "scripts/windows/cloud-premium-references/COPY_MANIFEST.json",
    "scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md",
    "scripts/windows/cloud-premium-references/issuer-date-evidence.mjs",
    "scripts/windows/new-a-fundamental-backlog-recovery.mjs",
    "scripts/windows/new-a-fundamental-stage.mjs",
    "scripts/windows/test-new-a-fundamental-backlog-recovery.mjs",
    "scripts/windows/test-new-a-fundamental-stage.mjs",
    "tests/test_new_a_fundamental_backlog.py",
    "tests/test_new_a_fundamental_publication_origin.py",
    "weak_early_beta/new_a/fundamental_backlog.py",
})
_FUJICCO_EVIDENCE_PRODUCT_SHA256 = "2ec0c6f78487258ad6250d228ce78011700326762aa5a45587c4e5765738525c"


_NEXT_SESSION_EXITS_BASELINE = "b40ecb192fe7b77daded6bb43956dc2e75ab2129"
_NEXT_SESSION_EXITS_ADDITIONS = frozenset({
    "tests/new_a_next_session_exits.test.cjs",
    "tests/test_new_a_next_session_exits.py",
})
_NEXT_SESSION_EXITS_PRODUCT_PATHS = _NEXT_SESSION_EXITS_ADDITIONS | frozenset({
    "weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs",
    "weak_early_beta/new_a/notifications.py",
})
_NEXT_SESSION_EXITS_PRODUCT_SHA256 = "ec6a0e6ce2827bb2d0afd94aeae0e8c62055ac673677a2c73f1ed246c5eca371"


_KAKAKU_OFFICIAL_HTML_BASELINE = "9a497eae8330c553d9540974f2dfc82c03b2969c"
_KAKAKU_OFFICIAL_HTML_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/verified-untimed-disclosures.json',
    'scripts/windows/new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/new-a-unpublished-fundamental-recovery.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
})
_KAKAKU_OFFICIAL_HTML_PRODUCT_SHA256 = "3c1e44495161d66a09ee5e289d28ed157a9c688f1631082f6ee90805e1f68bc5"


_LATE_NOTIFICATIONS_BASELINE = "290b5669a5b475ff1380c6870f051bbd12f3c7ec"
_LATE_NOTIFICATIONS_ADDITIONS = frozenset({
    "weak_early_beta/new_a/late_notifications.py",
    "scripts/windows/new-a-late-notification-recovery.mjs",
    "scripts/windows/test-new-a-late-notification-recovery.mjs",
    "tests/test_new_a_late_notifications.py",
    "tests/test_new_a_late_delivery.py",
})
_LATE_NOTIFICATIONS_PRODUCT_PATHS = _LATE_NOTIFICATIONS_ADDITIONS | frozenset({
    ".github/workflows/weak-early-beta-reliability.yml",
    "tests/test_new_a_unpublished_delivery.py",
    "weak_early_beta/new_a/cli.py",
    "weak_early_beta/new_a/notifications.py",
    "weak_early_beta/new_a/fundamental_unpublished_delivery.py",
    "weak_early_beta/new_a/AGENTS.md",
    "scripts/windows/new-a-task-route.cjs",
    "scripts/windows/task-entry-arbitration.mjs",
    "scripts/windows/weak-early-beta-task-entry.mjs",
    "scripts/windows/weak-early-beta-daily-runner.mjs",
    "scripts/windows/AGENTS.md",
})
# Exact reviewed product bytes; review modules are outside this digest.
_LATE_NOTIFICATIONS_PRODUCT_SHA256 = "fb99d91ef358b575af620b8ddb746046d536d9ebc411eaaed4909da28c2c9cd2"


_CARD_DETAILS_BASELINE = "5ed7a044b19069f011d328797a971a65a3b3b30a"
_CARD_DETAILS_PRODUCT_PATHS = frozenset({
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "tests/new_a_role_presentation_candidate.test.cjs",
})
_CARD_DETAILS_PRODUCT_SHA256 = "497fa318e9000d5893631ebc0b69e9b9748b8b24b4061dceff3f9582d453fe46"


_SHARED_ORDER_CAP_BASELINE = "89365c4bf293389a9b489ad579da984b599b44ac"
_SHARED_ORDER_CAP_PRODUCT_PATHS = frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_dashboard_details.test.cjs",
    "tests/new_a_entry_plan.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_connection.py",
    "tests/test_new_a_member_publisher.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak-early-beta-gate/src/new-a-preferences.ts",
    "weak_early_beta/new_a/member_reference_publication.py",
})
_SHARED_ORDER_CAP_PRODUCT_SHA256 = "a15898218b696e7c3bf4ca5e2037f2695321f62ab0571c9de57cc604143eaa7c"


_DEFENSIVE_LIMITS_BASELINE = "baca34b17e9c023052aab16f79372a84bc8d6271"
_DEFENSIVE_LIMITS_PRODUCT_PATHS = frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_analytics_presets.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "tests/test_new_a_member_publisher.py",
    "tests/test_new_a_settlement_recovery.py",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
    "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs",
    "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs",
    "weak-early-beta-gate/src/new-a-member-reference.ts",
    "weak-early-beta-gate/src/new-a-member-services.ts",
    "weak_early_beta/new_a/member_reference_publication.py",
    "weak_early_beta/new_a/settlement_recovery.py",
})
_DEFENSIVE_LIMITS_PRODUCT_SHA256 = "200f672f9b4c36f298c4648a01d1776a1a0dd2f4c735eacb44dc71ab9eba9f55"


_MEMBER_LINKS_BASELINE = "65389f05a6cad9a1a4f4516d39fc20014d2fb452"
_MEMBER_LINKS_PRODUCT_PATHS = frozenset({
    "tests/new_a_member_consistency.test.cjs",
    "tests/new_a_member_worker.test.cjs",
    "tests/new_a_role_presentation_candidate.test.cjs",
    "weak-early-beta-gate/scripts/build-new-a-member-frame.mjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js",
    "weak-early-beta-gate/src/new-a-role-facade.ts",
    "weak-early-beta-gate/src/new-a-role-integration.ts",
})
_MEMBER_LINKS_PRODUCT_SHA256 = "d123bbfc21e0720bde9bc7a4eff942b3c2adb3f6345c4dcb126e0258539967af"


_PRICE_LABELS_BASELINE = "c5fb0b97fcd62f3800bdf81e5ece9e697cbf1c0c"
_PRICE_LABELS_PRODUCT_PATHS = frozenset({
    "tests/cloud_bundle_sync.test.cjs",
    "tests/new_a_member_consistency.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js",
    "weak-early-beta-gate/scripts/new-a-ui-source/frame.html",
    "weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html",
})
_PRICE_LABELS_PRODUCT_SHA256 = "fcae075c5fcd2d8bb04c3e62e4b832d4b5f7631b0af1c6d195a25f819207aeaa"


_SCROLL_POSITION_BASELINE = "0413663b9eabaacd243a6041d68577b289a07a15"
_SCROLL_POSITION_PRODUCT_PATHS = frozenset({
    "tests/new_a_member_consistency.test.cjs",
    "weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js",
})
_SCROLL_POSITION_PRODUCT_SHA256 = "e30ef641e8c586331ab4a03514cf166c9d010c2ea647c68f8683b316bf23ae5f"


_ZERO_UPDATE_NOTIFICATION_BASELINE = "28ee0fd08ac8dafd6b39c3bbd01ac1559d9e7869"
_ZERO_UPDATE_NOTIFICATION_ADDITIONS = frozenset({"tests/test_new_a_zero_update_notifications.py"})
_ZERO_UPDATE_NOTIFICATION_PRODUCT_PATHS = _ZERO_UPDATE_NOTIFICATION_ADDITIONS | frozenset({
    ".github/workflows/weak-early-beta-reliability.yml",
    "tests/test_new_a_connection.py",
    "tests/test_new_a_next_session_exits.py",
    "weak_early_beta/new_a/notifications.py",
    "weak_early_beta/new_a/outbox.py",
})
_ZERO_UPDATE_NOTIFICATION_PRODUCT_SHA256 = 'aa1983aee3af68206d296820264b7e8a47a0d8a772491362d3d7e468250a2f3a'


_RESEARCH_AND_OWNER_AUTH_BASELINE = '9e6916f5558bf80d4e5cceb041f06b7b69e87ba1'
_RESEARCH_AND_OWNER_AUTH_ADDITIONS = frozenset({
    'scripts/windows/test-issuer-date-park24.mjs',
    'scripts/windows/cloud-owner-auth-diagnostics.py',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/sync-premium-research-procedure.mjs',
    'scripts/windows/test-sync-premium-research-procedure.mjs',
    'tests/test_new_a_owner_auth_diagnostics.py',
    'weak_early_beta/new_a/owner_auth_diagnostics.py',
})
_RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS = frozenset({
    '.github/workflows/weak-early-beta-reliability.yml',
    'scripts/windows/AGENTS.md',
    'scripts/windows/cloud-owner-auth-diagnostics.py',
    'scripts/windows/cloud-premium-references/AGENTS.md',
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/new-a-premium-format.mjs',
    'scripts/windows/sync-premium-research-procedure.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'scripts/windows/test-issuer-date-park24.mjs',
    'scripts/windows/test-sync-premium-research-procedure.mjs',
    'scripts/windows/weak-early-beta-fundamental-runner.mjs',
    'tests/test_new_a_owner_auth_diagnostics.py',
    'weak_early_beta/new_a/owner_auth_diagnostics.py',
})
_RESEARCH_AND_OWNER_AUTH_PRODUCT_SHA256 = '30b44fc62c8f3083b4a2a6212f101692a61851a26f7433e3656db410cdaf418c'


_EIR_INSTALLATION_BASELINE = '8d0d4dacfc2738d0dc8bd78d36f5671f8d03f840'
_EIR_INSTALLATION_PRODUCT_PATHS = frozenset({'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md', 'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs', 'scripts/windows/new-a-fundamental-stage.mjs', 'scripts/windows/test-new-a-fundamental-stage.mjs', 'scripts/windows/cloud-premium-references/COPY_MANIFEST.json', 'scripts/windows/test-issuer-date-evidence.mjs', 'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md', 'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs'})
_EIR_INSTALLATION_PRODUCT_SHA256 = '04def9875eac9d4cc6388b278f0779e64b9c276d49c1af4b462a83f449e3c5a8'

_XML_PUBLICATION_BASELINE = 'f5e7d6c1176e5e95b06cd063b532f496922c11b6'
_XML_PUBLICATION_PRODUCT_PATHS = frozenset({'scripts/windows/test-issuer-date-evidence.mjs', 'scripts/windows/test-new-a-fundamental-stage.mjs', 'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md', 'scripts/windows/new-a-fundamental-stage.mjs', 'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md', 'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs', 'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs', 'scripts/windows/cloud-premium-references/COPY_MANIFEST.json', 'scripts/windows/test-issuer-xml-chain.mjs'})
_XML_PUBLICATION_PRODUCT_SHA256 = '6709b4fa93518e8b3a328754a6354cb239d151e1fb107bab5dfe4ca9850d451e'

# Complete these exact source pins only after reviewing the final product diff.
# Empty preparation values deliberately refuse every candidate before Git reads.
_INDIVIDUAL_HTML_PUBLICATION_BASELINE = '85c4a8bcc71a688f019b8e6e7c962d718b07ce1e'
_INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS = frozenset({'scripts/windows/test-issuer-html-evidence.mjs', 'scripts/windows/test-new-a-fundamental-stage.mjs', 'scripts/windows/new-a-fundamental-stage.mjs', 'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs', 'scripts/windows/cloud-premium-references/COPY_MANIFEST.json', 'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md', 'scripts/windows/cloud-premium-references/issuer-html-evidence.mjs', 'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md', 'scripts/windows/test-issuer-date-evidence.mjs', 'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs'})
_INDIVIDUAL_HTML_PUBLICATION_ADDITIONS = frozenset({'scripts/windows/test-issuer-html-evidence.mjs', 'scripts/windows/cloud-premium-references/issuer-html-evidence.mjs'})
_INDIVIDUAL_HTML_PUBLICATION_PRODUCT_SHA256 = 'dd95988a31e035db3c971ce7af135a97b9a6c6933ada04a80dbd385fd0414774'

_LIVE_VIEW_BASELINE = '18694c50a4723b94e5a42d8d591c8a3c235bb66c'
LIVE_VIEW_BINDING = {
    **MEMBER_BINDING,
    'database_name': 'tentei-cloud-member-live',
    'database_id': 'b2dd18ff-3424-4132-8d38-f10596902d8a',
}
_LIVE_VIEW_PRODUCT_PATHS = frozenset({
    'tests/cloud_release_config.test.cjs',
    'tests/test-wrangler-query-bridge.cjs',
    'tests/test_new_a_member_archive.py',
    'tests/test_new_a_member_retention.py',
    'tests/test_new_a_wrangler_response.py',
    'weak-early-beta-gate/member-live-migrations/0001_history.sql',
    'weak-early-beta-gate/scripts/verify-release-config.mjs',
    'weak-early-beta-gate/wrangler.jsonc',
    'weak_early_beta/new_a/member_archive.py',
    'weak_early_beta/new_a/member_publication.py',
    'weak_early_beta/new_a/member_retention.py',
    'weak_early_beta/new_a/publisher.py',
    'weak_early_beta/new_a/wrangler-query.cjs',
})
_LIVE_VIEW_ADDITIONS = frozenset({
    'tests/test_new_a_member_archive.py',
    'tests/test_new_a_member_retention.py',
    'weak-early-beta-gate/member-live-migrations/0001_history.sql',
    'weak_early_beta/new_a/member_archive.py',
    'weak_early_beta/new_a/member_retention.py',
})
_LIVE_VIEW_PRODUCT_SHA256 = 'dbc1590227347c852284d767846c315c4937e43d6a52559ae359456ab8bb40c6'
_LIVE_VIEW_CONFIG_BEFORE_SHA256 = '0f9e46d3a89aa1a4cc558c19603d64373894f7e5cad055cb02da1029336e25f0'
_LIVE_VIEW_CONFIG_AFTER_SHA256 = '71e6b268b05c22884e6d33331c3763f80d324696eca78ed656b50e60d2932e49'

_NOTIFICATION_RESUME_BASELINE = 'b7a7dff4525050ab142abeef681bcba82e45f86e'
_NOTIFICATION_RESUME_PRODUCT_PATHS = frozenset({
    'tests/cloud_role_runtime.test.cjs',
    'tests/new_a_event_filter.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push.test.cjs',
    'tests/new_a_member_push_core.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/new_a_owner_push.test.cjs',
    'tests/test_new_a_notification_assets.py',
    'weak-early-beta-gate/scripts/event-calendar.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/src/cloud-push-dispatch.ts',
    'weak-early-beta-gate/src/new-a-member-push-core.ts',
    'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
    'weak-early-beta-gate/src/new-a-member-push.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak_early_beta/new_a/notifications.py',
})
_NOTIFICATION_RESUME_ADDITIONS = frozenset()
_NOTIFICATION_RESUME_PRODUCT_SHA256 = '084cc3b50390ab87d9ae8d1890b8b0da80868bee69a1bd8fe471b7b96a47b8b2'
_NOTIFICATION_RESUME_CONFIG_SHA256 = '0f9e46d3a89aa1a4cc558c19603d64373894f7e5cad055cb02da1029336e25f0'

_STATE_STORAGE_BASELINE = 'd7ccd7e41952760010f932af56b6a128784ac959'
_STATE_STORAGE_PRODUCT_PATHS = frozenset({
    'tests/cloud_release_config.test.cjs',
    'tests/new_a_member_push.test.cjs',
    'tests/new_a_member_push_core.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_selection_runtime.test.cjs',
    'tests/new_a_member_stage_config.test.mjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/test-wrangler-query-bridge.cjs',
    'tests/test_new_a_member_push_host.py',
    'tests/test_new_a_wrangler_response.py',
    'weak-early-beta-gate/member-state-migrations/0001_member_state.sql',
    'weak-early-beta-gate/scripts/prepare-new-a-member-stage.mjs',
    'weak-early-beta-gate/scripts/verify-release-config.mjs',
    'weak-early-beta-gate/src/new-a-member-push-core.ts',
    'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
    'weak-early-beta-gate/src/new-a-member-push.ts',
    'weak-early-beta-gate/src/new-a-member-storage.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak-early-beta-gate/wrangler.jsonc',
    'weak_early_beta/new_a/member_push_host.py',
    'weak_early_beta/new_a/publisher.py',
    'weak_early_beta/new_a/wrangler-query.cjs',
})
_STATE_STORAGE_ADDITIONS = frozenset({
    'weak-early-beta-gate/member-state-migrations/0001_member_state.sql',
})
_STATE_STORAGE_PRODUCT_SHA256 = 'c83c418952be96fb5efe7a1086eb30ab5746ad9a8c9031249bcfedbc1669c932'
_STATE_STORAGE_CONFIG_BEFORE_SHA256 = '8a75add1d80b9afa827a98baf0c8f4cd20b89ef71f47e584ae33d084f9acf70f'
_STATE_STORAGE_CONFIG_AFTER_SHA256 = '0f9e46d3a89aa1a4cc558c19603d64373894f7e5cad055cb02da1029336e25f0'
_STATE_STORAGE_ANCHOR = b'      "migrations_dir": "member-migrations"\n    }'
_STATE_STORAGE_INSERT = b''',
    {
      "binding": "CLOUD_MEMBER_STATE_DB",
      "database_name": "tentei-cloud-member-state",
      "database_id": "7f3ee8d9-f935-44c9-b27b-1f4166e27767",
      "remote": false,
      "migrations_dir": "member-state-migrations"
    }'''

_FILTER_CONTROLS_BASELINE = '42724e21da4f8e53bb25b013452698e5f308378c'
_FILTER_CONTROLS_PRODUCT_PATHS = frozenset({
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/new_a_member_selection_runtime.test.cjs',
    'tests/new_a_member_storage.test.cjs',
    'tests/new_a_role_settings_candidate.test.cjs',
    'weak-early-beta-gate/package.json',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/settings-dialog.js',
    'weak-early-beta-gate/src/new-a-member-storage.ts',
})
_FILTER_CONTROLS_ADDITIONS = frozenset({
    'tests/new_a_member_selection_runtime.test.cjs',
})
_FILTER_CONTROLS_PRODUCT_SHA256 = 'f8c5d21443c8dacc90c9a6c84e9a4a9a8ac4ea0da06d7861778e4a076ca54fcb'

_EVENT_DISPLAY_BASELINE = '63680d3585c30cb59658c409bdf321ea0650da7e'
_EVENT_DISPLAY_PRODUCT_PATHS = frozenset({
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/new_a_role_presentation_candidate.test.cjs',
    'weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
})
_EVENT_DISPLAY_ADDITIONS = frozenset({
    'weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql',
})
_EVENT_DISPLAY_PRODUCT_SHA256 = 'fdd78c7d78ea5e2b81784e7cd40c5ce41e7738c76ff38bd2d3463f17820028b3'

_EVENT_FILTER_BASELINE = '0c3fe5123005bbf5201bc9a682cbc172811be06f'
_EVENT_FILTER_PRODUCT_PATHS = frozenset({
    'scripts/windows/test-new-a-runner.mjs',
    'scripts/windows/weak-early-beta-daily-runner.mjs',
    'tests/cloud_bundle_sync.test.cjs',
    'tests/new_a_event_filter.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push.test.cjs',
    'tests/new_a_member_push_core.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/new_a_member_storage.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_role_settings_candidate.test.cjs',
    'tests/test_new_a_event_calendar.py',
    'tests/test_new_a_event_sources.py',
    'tests/test_new_a_member_publisher.py',
    'tests/test_new_a_member_push_host.py',
    'tests/test_new_a_notification_assets.py',
    'tests/test_new_a_zero_update_notifications.py',
    'weak-early-beta-gate/member-migrations/0007_new_a_member_push.sql',
    'weak-early-beta-gate/package.json',
    'weak-early-beta-gate/scripts/build-new-a-frame.mjs',
    'weak-early-beta-gate/scripts/build-new-a-member-frame.mjs',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-180.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-192.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-512.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-maskable-512.png',
    'weak-early-beta-gate/scripts/event-calendar.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/reference-analytics.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/reference-analytics.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs',
    'weak-early-beta-gate/src/new-a-member-projection.ts',
    'weak-early-beta-gate/src/new-a-member-push-core.ts',
    'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
    'weak-early-beta-gate/src/new-a-member-push.ts',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak-early-beta-gate/src/new-a-member-services.ts',
    'weak-early-beta-gate/src/new-a-member-storage.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak_early_beta/new_a/event_calendar.py',
    'weak_early_beta/new_a/event_sources.py',
    'weak_early_beta/new_a/member_publication.py',
    'weak_early_beta/new_a/member_push_host.py',
    'weak_early_beta/new_a/member_reference_publication.py',
    'weak_early_beta/new_a/notifications.py',
})
_EVENT_FILTER_ADDITIONS = frozenset({
    'tests/new_a_event_filter.test.cjs',
    'tests/new_a_member_push.test.cjs',
    'tests/new_a_member_push_core.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/test_new_a_event_calendar.py',
    'tests/test_new_a_event_sources.py',
    'tests/test_new_a_member_push_host.py',
    'weak-early-beta-gate/member-migrations/0007_new_a_member_push.sql',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-180.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-192.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-512.png',
    'weak-early-beta-gate/scripts/cloud-app-icons/cloud-maskable-512.png',
    'weak-early-beta-gate/scripts/event-calendar.cjs',
    'weak-early-beta-gate/src/new-a-member-push-core.ts',
    'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
    'weak-early-beta-gate/src/new-a-member-push.ts',
    'weak_early_beta/new_a/event_calendar.py',
    'weak_early_beta/new_a/event_sources.py',
    'weak_early_beta/new_a/member_push_host.py',
})
_EVENT_FILTER_PRODUCT_SHA256 = '991a50d908bb06aaf5f9d3fa655a14ff09806ebbacf16a524fdc856486f24e6a'

_EVIDENCE_DATA_BASELINE = '41d4789283366bf6d09ec6a7219cd80a03992489'
_EVIDENCE_DATA_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/test-issuer-evidence-data.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'tests/test_new_a_evidence_data.py',
    'tests/test_new_a_fundamental_publication_origin.py',
    'weak_early_beta/historical_fundamentals.py',
    'weak_early_beta/new_a/fundamental_backlog.py',
    'weak_early_beta/new_a/fundamentals.py',
    'weak_early_beta/scripts/post_historical_snapshot.mjs',
})
_EVIDENCE_DATA_ADDITIONS = frozenset({
    'scripts/windows/test-issuer-evidence-data.mjs',
    'tests/test_new_a_evidence_data.py',
})
_EVIDENCE_DATA_PRODUCT_SHA256 = 'f14c42f2cc346c5e687b75dc57add75c71b29108392202c0fcbfcd953438a589'

_RETAINED_RUNTIME_BASELINE = '6f62338b3023997d681c76d09101dc8d78c61dc1'
_RETAINED_RUNTIME_PRODUCT_PATHS = frozenset({
    'scripts/windows/new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/new-a-late-notification-recovery.mjs',
    'scripts/windows/new-a-unpublished-fundamental-recovery.mjs',
    'scripts/windows/test-new-a-fundamental-backlog-recovery.mjs',
    'scripts/windows/test-new-a-late-notification-recovery.mjs',
    'scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs',
    'scripts/windows/weak-early-beta-fundamental-runner.mjs',
    'tests/test_new_a_approval_git.py',
    'tests/test_new_a_fundamental_publication_origin.py',
    'tests/test_new_a_notification_fundamentals.py',
    'weak_early_beta/new_a/approval_git.py',
    'weak_early_beta/new_a/fundamental_backlog.py',
    'weak_early_beta/new_a/notification_fundamentals.py',
    'weak_early_beta/new_a/run.py',
})
_RETAINED_RUNTIME_PRODUCT_SHA256 = '15637274a26f2f661710609c314de293b7a84ecbb063ca1368f80e1e7d8dddb9'

_VISIBLE_BY_BASELINE = '479e324ccef0ead1322dd8fc9d1b95c59c9b4ff2'
_VISIBLE_BY_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/cloud-premium-references/PREMIUM_CLOUD_WORKER.mjs',
    'scripts/windows/cloud-premium-references/SOURCE_COMPANION_REVIEW.md',
    'scripts/windows/cloud-premium-references/issuer-date-evidence.mjs',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/new-a-unpublished-fundamental-recovery.mjs',
    'scripts/windows/test-issuer-visible-by.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'scripts/windows/test-new-a-unpublished-fundamental-recovery.mjs',
    'tests/test_new_a_visible_by.py',
    'weak_early_beta/historical_fundamentals.py',
    'weak_early_beta/scripts/post_historical_snapshot.mjs',
})
_VISIBLE_BY_ADDITIONS = frozenset({
    'scripts/windows/test-issuer-visible-by.mjs',
    'tests/test_new_a_visible_by.py',
})
_VISIBLE_BY_PRODUCT_SHA256 = 'd8b060214574489327a7cd23d599d6109cc2569caf0d76257c58ebcbfcd5fe37'

_DIVIDEND_PAYMENT_BASELINE = '736e4bb02120c8919302a17503068fcd096528c9'
_DIVIDEND_PAYMENT_PRODUCT_PATHS = frozenset({
    'tests/new_a_dividend_engine.test.cjs',
    'tests/new_a_dividend_ui.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/test_new_a_dividend_ledger.py',
    'tests/test_new_a_dividend_updates.py',
    'tests/test_new_a_member_publisher.py',
    'weak-early-beta-gate/package.json',
    'weak-early-beta-gate/scripts/dividend-history.json',
    'weak-early-beta-gate/scripts/dividends.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/reference-analytics.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak-early-beta-gate/src/new-a-member-services.ts',
    'weak_early_beta/corporate_actions.py',
    'weak_early_beta/new_a/dividend_ledger.py',
    'weak_early_beta/new_a/dividend_updates.py',
    'weak_early_beta/new_a/member_reference_publication.py',
    'weak_early_beta/new_a/notifications.py',
    'weak_early_beta/new_a/source.py',
})
_DIVIDEND_PAYMENT_ADDITIONS = frozenset({
    'tests/new_a_dividend_engine.test.cjs',
    'tests/new_a_dividend_ui.test.cjs',
    'tests/test_new_a_dividend_ledger.py',
    'tests/test_new_a_dividend_updates.py',
    'weak-early-beta-gate/scripts/dividend-history.json',
    'weak-early-beta-gate/scripts/dividends.cjs',
    'weak_early_beta/new_a/dividend_ledger.py',
    'weak_early_beta/new_a/dividend_updates.py',
})
_DIVIDEND_PAYMENT_PRODUCT_SHA256 = '0fe16a3aa9aa5896d1aca4e910d719c801918c029d484b971beb68b363571ee4'

_DIVIDEND_LABEL_BASELINE = 'e143fba0d29efda6e97452e778180ad561ecb9f8'
_DIVIDEND_LABEL_PRODUCT_PATHS = frozenset({
    'tests/new_a_dividend_ui.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/test_new_a_member_publisher.py',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/reference-analytics.cjs',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak_early_beta/new_a/member_reference_publication.py',
})
_DIVIDEND_LABEL_PRODUCT_SHA256 = 'b3f77d289581b2cbc85790d1842c74aec61917f7f7e5b6f201c44cb8e557cf20'

_DIVIDEND_BADGE_BASELINE = '12912e075ae0162c176b97a1d02731149320f374'
_DIVIDEND_BADGE_PRODUCT_PATHS = frozenset({
    'tests/cloud_bundle_sync.test.cjs',
    'tests/new_a_dividend_ui.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/test_new_a_member_publisher.py',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak_early_beta/new_a/member_reference_publication.py',
})
_DIVIDEND_BADGE_PRODUCT_SHA256 = 'f6399027c319467e5264894076c3417579adb6369c92cee3f1294d061b9224e6'

_MONTHLY_SIZING_BASELINE = '70b9f7d264423dc5c2e6b65e31d039cee775d6a9'
_MONTHLY_SIZING_PRODUCT_PATHS = frozenset({
    'tests/cloud_bundle_sync.test.cjs',
    'tests/new_a_dashboard_details.test.cjs',
    'tests/new_a_entry_plan.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_monthly_sizing.test.cjs',
    'tests/new_a_role_presentation_candidate.test.cjs',
    'tests/test_new_a_member_publisher.py',
    'tests/test_new_a_notification_assets.py',
    'weak-early-beta-gate/package.json',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/finite-controller.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-presentation.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/owner-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/engine/dataset-runtime.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/engine/finite-engine.cjs',
    'weak-early-beta-gate/scripts/new-a-ui-source/frame.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/guide-body.html',
    'weak-early-beta-gate/scripts/new-a-ui-source/reference-history.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-entry-plan.cjs',
    'weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs',
    'weak-early-beta-gate/src/new-a-member-reference.ts',
    'weak-early-beta-gate/src/new-a-member-services.ts',
    'weak_early_beta/new_a/member_reference_publication.py',
    'weak_early_beta/new_a/notifications.py',
})
_MONTHLY_SIZING_ADDITIONS = frozenset({'tests/new_a_monthly_sizing.test.cjs'})
_MONTHLY_SIZING_PRODUCT_SHA256 = 'b208e91a5da51eb479c720dac80dadfc03a4dec88cc94e99915ee5626ada5811'

_RESEARCH_PROCEDURE_BASELINE = 'cf0e56bbf91a0d5a44d432c0171c05b4fa85ee88'
_RESEARCH_PROCEDURE_PRODUCT_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/new-a-fundamental-stage.mjs',
})
_RESEARCH_PROCEDURE_PRODUCT_SHA256 = 'c40ba069c6c606505f27b77deca1848fc8b5fd93847bd43a1555efc973097815'

_HISTORY_CAPACITY_BASELINE = '6237f2742e3ed5f61e153803aefd2a9326bf4f77'
_HISTORY_CAPACITY_PRODUCT_PATHS = frozenset({
    'tests/test_new_a_fundamentals.py',
    'tests/test_new_a_member_publisher.py',
    'tests/test_new_a_wrangler_write.py',
    'weak_early_beta/new_a/fundamentals.py',
    'weak_early_beta/new_a/member_publisher.py',
    'weak_early_beta/new_a/publisher.py',
})
_HISTORY_CAPACITY_PRODUCT_SHA256 = 'bda908770871a6fce3931db6ec94aa441a4ca534abc4c1a297c39d69a63d520b'

def _live_view_config(original):
    if hashlib.sha256(original).hexdigest() != _LIVE_VIEW_CONFIG_BEFORE_SHA256:
        raise ValueError("Live view predecessor differs from the approved Worker configuration")
    expected = original
    for key in ("database_name", "database_id"):
        before = json.dumps(MEMBER_BINDING[key]).encode("ascii")
        after = json.dumps(LIVE_VIEW_BINDING[key]).encode("ascii")
        if original.count(before) != 1 or after in original:
            raise ValueError("Live view requires two unique member D1 identity changes")
        expected = expected.replace(before, after)
    current = json.loads(expected)
    members = [db for db in current["d1_databases"] if db.get("binding") == "CLOUD_MEMBER_DB"]
    if (hashlib.sha256(expected).hexdigest() != _LIVE_VIEW_CONFIG_AFTER_SHA256
            or members != [LIVE_VIEW_BINDING] or current["env"]["preview"]["d1_databases"] != []):
        raise ValueError("Live view delta differs from the approved Worker configuration")
    return expected


def _state_storage_config(original):
    if (hashlib.sha256(original).hexdigest() != _STATE_STORAGE_CONFIG_BEFORE_SHA256
            or original.count(_STATE_STORAGE_ANCHOR) != 1):
        raise ValueError("State storage predecessor differs from approved Worker configuration")
    expected = original.replace(_STATE_STORAGE_ANCHOR, _STATE_STORAGE_ANCHOR + _STATE_STORAGE_INSERT)
    if hashlib.sha256(expected).hexdigest() != _STATE_STORAGE_CONFIG_AFTER_SHA256:
        raise ValueError("State storage delta differs from approved Worker configuration")
    return expected


_CONTINUITY_BASELINE = '1966c49828ff85be66ea040a69e12f355821e83d'
_CONTINUITY_PRODUCT_PATHS = frozenset({
    'weak-early-beta-gate/AGENTS.md',
    '.github/workflows/weak-early-beta-reliability.yml',
    '.github/workflows/weak-early-beta-report-deploy.yml',
    'weak-early-beta-gate/src/new-a-member-release.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/member-migrations/0009_new_a_member_runner_transition.sql',
    'weak-early-beta-gate/scripts/prepare-reviewed-version.mjs',
    'weak_early_beta/new_a/member_release_continuity.py',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/test_new_a_member_release_continuity.py',
    'tests/cloud_version_upload.test.mjs',
    'weak-early-beta-gate/CLOUD_MEMBER_CONTINUITY_RELEASE.md',
})
_CONTINUITY_ADDITIONS = frozenset({
    'weak-early-beta-gate/member-migrations/0009_new_a_member_runner_transition.sql',
    'weak-early-beta-gate/scripts/prepare-reviewed-version.mjs',
    'weak_early_beta/new_a/member_release_continuity.py',
    'tests/test_new_a_member_release_continuity.py',
    'tests/cloud_version_upload.test.mjs',
    'weak-early-beta-gate/CLOUD_MEMBER_CONTINUITY_RELEASE.md',
})
_CONTINUITY_PRODUCT_SHA256 = '668e3017ddebdc1e74c617da01583246a00c5b2af9dd2a65e3826d39a65544c3'

_INTERNAL_CONTINUITY_PRODUCT_PATHS = frozenset({
    '.github/workflows/weak-early-beta-reliability.yml',
    '.github/workflows/weak-early-beta-report-deploy.yml',
    'tests/cloud_version_upload.test.mjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_role_facade_candidate.test.cjs',
    'tests/test_new_a_detection_output.py',
    'tests/test_new_a_member_release_continuity.py',
    'weak-early-beta-gate/AGENTS.md',
    'weak-early-beta-gate/CLOUD_INTERNAL_CONTINUITY_RELEASE.md',
    'weak-early-beta-gate/member-migrations/0009_new_a_member_runner_transition.sql',
    'weak-early-beta-gate/scripts/prepare-reviewed-version.mjs',
    'weak-early-beta-gate/src/new-a-member-release.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak_early_beta/new_a/detection_output.py',
    'weak_early_beta/new_a/fundamental_mixed_origin.py',
    'weak_early_beta/new_a/fundamental_publication_origin.py',
    'weak_early_beta/new_a/fundamental_unpublished_origin.py',
    'weak_early_beta/new_a/member_release_continuity.py',
    'weak_early_beta/new_a/run.py',
})
_INTERNAL_CONTINUITY_ADDITIONS = frozenset({'weak-early-beta-gate/member-migrations/0009_new_a_member_runner_transition.sql', 'weak-early-beta-gate/CLOUD_INTERNAL_CONTINUITY_RELEASE.md', 'weak-early-beta-gate/scripts/prepare-reviewed-version.mjs', 'tests/cloud_version_upload.test.mjs', 'tests/test_new_a_member_release_continuity.py', 'tests/test_new_a_detection_output.py', 'weak_early_beta/new_a/detection_output.py', 'weak_early_beta/new_a/member_release_continuity.py'})
_INTERNAL_CONTINUITY_PRODUCT_SHA256 = '44c87fa0f3f91ef582e5d7e3dbc5855f95db48a38d7030f593e3334bfebe3d09'
_INTERNAL_REPAIR_COMPONENT = 'fe8a5843aba2c9414a3c01c3e5d73e0e92656e1c'

_MARKET_CALENDAR_BASELINE = 'cbecb37503410489fe415aee438009a23d347b5a'
_MARKET_CALENDAR_PRODUCT_PATHS = frozenset({
    '.github/workflows/weak-early-beta-reliability.yml',
    'scripts/windows/weak-early-beta-daily-runner.mjs',
    'weak_early_beta/new_a/AGENTS.md',
    'weak_early_beta/new_a/market_calendar.py',
    'weak_early_beta/new_a/run.py',
    'weak_early_beta/new_a/restriction_exits.py',
    'weak_early_beta/new_a/lifecycle_notice_inputs.py',
    'weak_early_beta/new_a/owner_notice_producer.py',
    'tests/test_new_a_market_calendar.py',
})
_MARKET_CALENDAR_ADDITIONS = frozenset({'weak_early_beta/new_a/market_calendar.py', 'tests/test_new_a_market_calendar.py'})
_MARKET_CALENDAR_PRODUCT_SHA256 = '488107853fa317c205238b085b02be37d555240247fd25983c00cc455aae333c'


_NOTICE_BASELINE = '44d40417b608d6b6df6cf4fd8e575bb1de579bba'
_NOTICE_COMPONENT = 'e75feb99cbd5d1ce3a64bbddf244797c687c2c0d'
_NOTICE_REVIEW_EXTRA_PATHS = frozenset({
    '.github/workflows/weak-early-beta-reliability.yml',
    'tests/test_new_a_member_release_continuity.py',
    'weak_early_beta/new_a/member_release_continuity.py',
})
_NOTICE_REVIEW_PATHS = _SUCCESSOR_REVIEW_PATHS | _NOTICE_REVIEW_EXTRA_PATHS
_NOTICE_PRODUCT_PATHS = frozenset({
    'scripts/windows/new-a-delivery-notifications.mjs',
    'scripts/windows/test-new-a-delivery-notifications.mjs',
    'scripts/windows/test-new-a-runner.mjs',
    'scripts/windows/weak-early-beta-daily-runner.mjs',
    'tests/new_a_member_push_dispatch.test.cjs',
    'tests/test_new_a_delivery_notifications.py',
    'tests/test_new_a_member_push_boundary.py',
    'tests/test_new_a_member_push_host.py',
    'tests/test_new_a_member_push_origin.py',
    'tests/test_new_a_member_push_recovery.py',
    'tests/test_new_a_unpublished_delivery.py',
    'weak-early-beta-gate/src/new-a-member-push-dispatch.ts',
    'weak_early_beta/new_a/delivery_notifications.py',
    'weak_early_beta/new_a/fundamental_unpublished_delivery.py',
    'weak_early_beta/new_a/member_push_boundary.py',
    'weak_early_beta/new_a/member_push_host.py',
    'weak_early_beta/new_a/member_push_origin.py',
    'weak_early_beta/new_a/member_push_recovery.py',
})
_NOTICE_ADDITIONS = frozenset({
    'scripts/windows/new-a-delivery-notifications.mjs',
    'scripts/windows/test-new-a-delivery-notifications.mjs',
    'tests/test_new_a_delivery_notifications.py',
    'tests/test_new_a_member_push_boundary.py',
    'tests/test_new_a_member_push_origin.py',
    'tests/test_new_a_member_push_recovery.py',
    'weak_early_beta/new_a/delivery_notifications.py',
    'weak_early_beta/new_a/member_push_boundary.py',
    'weak_early_beta/new_a/member_push_origin.py',
    'weak_early_beta/new_a/member_push_recovery.py',
})
_NOTICE_DEFERRED_AND_DECODER_PATHS = frozenset({
    'scripts/windows/cloud-premium-references/AGENTS.md',
    'scripts/windows/cloud-premium-references/COPY_MANIFEST.json',
    'scripts/windows/cloud-premium-references/FUNDAMENTAL_RESEARCH_PROCEDURE.md',
    'scripts/windows/new-a-fundamental-stage.mjs',
    'scripts/windows/test-new-a-fundamental-stage.mjs',
    'tests/new_a_member_consistency.test.cjs',
    'tests/new_a_member_push_ui.test.cjs',
    'tests/new_a_member_worker.test.cjs',
    'tests/new_a_role_facade_candidate.test.cjs',
    'tests/test_new_a_detection_output.py',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-loader.js',
    'weak-early-beta-gate/scripts/new-a-ui-source/assets/member-settings.js',
    'weak-early-beta-gate/src/new-a-member-release.ts',
    'weak-early-beta-gate/src/new-a-role-facade.ts',
    'weak-early-beta-gate/src/new-a-role-integration.ts',
    'weak_early_beta/new_a/detection_output.py',
    'weak_early_beta/new_a/fundamental_mixed_origin.py',
    'weak_early_beta/new_a/fundamental_publication_origin.py',
    'weak_early_beta/new_a/fundamental_unpublished_origin.py',
    'weak_early_beta/new_a/run.py',
})
_NOTICE_PRODUCT_SHA256 = '87cb29aa2ab156e0ac7ab6bf447e899428291b962a7d991308fee08d4996cd41'
_NOTICE_CONTINUITY_PATH = 'weak_early_beta/new_a/member_release_continuity.py'
_NOTICE_CONTINUITY_BEFORE = b"REVIEW_SCHEMAS = frozenset({REVIEW_SCHEMA,'NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1'})"
_NOTICE_CONTINUITY_AFTER = b"REVIEW_SCHEMAS = frozenset({REVIEW_SCHEMA,'NEW_A_MEMBER_INTERNAL_CONTINUITY_AND_DETECTION_OUTPUT_REVIEW_V1','NEW_A_MEMBER_NOTIFICATION_CONCURRENT_RELEASE_REVIEW_V1'})"

def _check_notice_successor(repo, baseline, candidate):
    if (baseline != _NOTICE_BASELINE or len(_NOTICE_PRODUCT_PATHS) != 18 or len(_SUCCESSOR_REVIEW_PATHS) != 4
            or len(_NOTICE_REVIEW_PATHS) != 7 or not _NOTICE_ADDITIONS < _NOTICE_PRODUCT_PATHS
            or _NOTICE_PRODUCT_PATHS & (_NOTICE_REVIEW_PATHS | acceptance.AUTH_FILES | {CONFIG} | _NOTICE_DEFERRED_AND_DECODER_PATHS)
            or not re.fullmatch(r'[a-f0-9]{40}', _NOTICE_COMPONENT or '')
            or not re.fullmatch(r'[a-f0-9]{64}', _NOTICE_PRODUCT_SHA256 or '')):
        raise ValueError('Notification-only product and separate review scope are not pinned')
    for commit in (candidate, _NOTICE_COMPONENT):
        header = git(repo, '--no-replace-objects', 'cat-file', 'commit', commit).partition(b'\n\n')[0]
        if [line for line in header.split(b'\n') if line.startswith(b'parent ')] != [b'parent ' + baseline.encode()]:
            raise ValueError('Notification-only release requires the exact single Git parent')
    component_paths = _successor_paths(repo, baseline, _NOTICE_COMPONENT, allowed_additions=_NOTICE_ADDITIONS)
    candidate_paths = _successor_paths(repo, baseline, candidate, allowed_additions=_NOTICE_ADDITIONS)
    if component_paths != _NOTICE_PRODUCT_PATHS or candidate_paths != _NOTICE_PRODUCT_PATHS | _NOTICE_REVIEW_PATHS:
        raise ValueError('Notification-only release differs from the exact product and review scope')
    if any(_product_digest(repo, commit, _NOTICE_PRODUCT_PATHS) != _NOTICE_PRODUCT_SHA256
            for commit in (_NOTICE_COMPONENT, candidate)):
        raise ValueError('Notification-only release differs from the exact reviewed component bytes')
    before = git(repo, 'show', f'{baseline}:{_NOTICE_CONTINUITY_PATH}')
    after = git(repo, 'show', f'{candidate}:{_NOTICE_CONTINUITY_PATH}')
    if before.count(_NOTICE_CONTINUITY_BEFORE) != 1 or after != before.replace(_NOTICE_CONTINUITY_BEFORE, _NOTICE_CONTINUITY_AFTER):
        raise ValueError('Notification continuity may add only its exact schema enumeration')

_RESTORED_NOTIFICATION_BASELINE = '1966c49828ff85be66ea040a69e12f355821e83d'
_RESTORED_NOTIFICATION_COMPONENT = 'a16072b3d29fdb692340c40bc5cba44e9cc91af2'
_RESTORED_NOTIFICATION_CHAIN_PATHS = frozenset({
    'weak_early_beta/new_a/release_restoration_chain.py',
    'tests/test_new_a_release_restoration_chain.py',
})
_RESTORED_NOTIFICATION_COMPONENT_PATHS = _INTERNAL_CONTINUITY_PRODUCT_PATHS | _NOTICE_PRODUCT_PATHS | _NOTICE_REVIEW_PATHS
_RESTORED_NOTIFICATION_PATHS = _RESTORED_NOTIFICATION_COMPONENT_PATHS | _RESTORED_NOTIFICATION_CHAIN_PATHS
_RESTORED_NOTIFICATION_STABLE_PATHS = _RESTORED_NOTIFICATION_COMPONENT_PATHS - _NOTICE_REVIEW_PATHS
_RESTORED_NOTIFICATION_STABLE_SHA256 = 'f73b40f27e2543346d2b2978d6b3fc95c7b61fb64035f336c9f3fcad8803ca4f'
# Exact independently tested fixture-only correction; all other product bytes
# and every previous reviewed core/authorization check remain unchanged.
_RESTORED_CLOCK_TEST_PATH = 'scripts/windows/test-new-a-runner.mjs'
_RESTORED_CLOCK_TEST_OLD_BLOB = '1f67e47e62790860da1a6621a8987feb14b2628c'
_RESTORED_CLOCK_TEST_NEW_BLOB = '662e8d0874b0da9a2ca08905696d582b01ab49b7'
_RESTORED_CLOCK_STABLE_SHA256 = '524a7b9df7493db241b7683ecb1b687f4b35cd6ce8501fbcc20a8e78f760f12e'
_RESTORED_CLOCK_NOTICE_SHA256 = '9f4decabc4e4bd719de0dc03c7bbb2f1cc1533489475ecd15605c0f606ceb6a9'
_RESTORED_NOTIFICATION_ADDITIONS = _INTERNAL_CONTINUITY_ADDITIONS | _NOTICE_ADDITIONS | _RESTORED_NOTIFICATION_CHAIN_PATHS
# Exact reviewed core blobs are installed only after the parallel core review.
# An unfinished registration must fail closed, never infer a future core SHA.
_RESTORED_NOTIFICATION_CORE_BLOBS = {
    'weak_early_beta/new_a/member_ordinary_acceptance.py': '85b6fe28cdac6e943706391a7f9c53001b16b1de',
    'weak_early_beta/new_a/member_release_continuity.py': '926f5ccde50c15c6fcc3942207a4768a437e11bf',
    'weak_early_beta/new_a/release_restoration_chain.py': '00a63a154fdd208edb70f830402c5e42c9812e19',
    'tests/test_new_a_release_restoration_chain.py': 'e68949376797dfbf6df5a2394b969965dd37968e',
}


def _regular_blob_map(repo, commit, paths):
    records = git(repo, '--no-replace-objects', 'ls-tree', '-z', commit, '--', *sorted(paths)).split(b'\0')
    if records[-1] != b'':
        raise ValueError('Restored notification regular full-OID inventory is truncated')
    found = {}
    for record in records[:-1]:
        metadata, separator, name = record.partition(b'\t')
        fields = metadata.split()
        path = name.decode('utf-8')
        if (not separator or len(fields) != 3 or fields[:2] != [b'100644',b'blob']
                or re.fullmatch(b'[a-f0-9]{40}',fields[2]) is None or fields[2] == b'0'*40
                or path not in paths or path in found):
            raise ValueError('Restored notification requires exact regular blobs and full OIDs')
        found[path] = fields[2].decode('ascii')
    if set(found) != set(paths):
        raise ValueError('Restored notification regular full-OID inventory differs')
    return found


def _check_restored_notification_successor(repo, baseline, candidate):
    core_paths = {'weak_early_beta/new_a/member_ordinary_acceptance.py',
                  'weak_early_beta/new_a/member_release_continuity.py'} | _RESTORED_NOTIFICATION_CHAIN_PATHS
    if (baseline != _RESTORED_NOTIFICATION_BASELINE or len(_RESTORED_NOTIFICATION_PATHS) != 44
            or len(_RESTORED_NOTIFICATION_STABLE_PATHS) != 35 or len(_SUCCESSOR_REVIEW_PATHS) != 4
            or len(_NOTICE_REVIEW_PATHS) != 7 or set(_RESTORED_NOTIFICATION_CORE_BLOBS) != core_paths
            or any(re.fullmatch(r'[a-f0-9]{40}',str(value)) is None or value == '0'*40
                   for value in _RESTORED_NOTIFICATION_CORE_BLOBS.values())):
        raise ValueError('Restored notification exact reviewed core blobs are not pinned')
    header = git(repo,'--no-replace-objects','cat-file','commit',candidate).partition(b'\n\n')[0]
    if [line for line in header.split(b'\n') if line.startswith(b'parent ')] != [b'parent '+baseline.encode()]:
        raise ValueError('Restored notification requires the exact single Git parent')
    component_paths = _successor_paths(repo,baseline,_RESTORED_NOTIFICATION_COMPONENT,
        allowed_additions=_RESTORED_NOTIFICATION_ADDITIONS)
    candidate_paths = _successor_paths(repo,baseline,candidate,allowed_additions=_RESTORED_NOTIFICATION_ADDITIONS)
    if component_paths != _RESTORED_NOTIFICATION_COMPONENT_PATHS or candidate_paths != _RESTORED_NOTIFICATION_PATHS:
        raise ValueError('Restored notification differs from the exact combined source scope')
    component = _regular_blob_map(repo,_RESTORED_NOTIFICATION_COMPONENT,_RESTORED_NOTIFICATION_COMPONENT_PATHS)
    proposed = _regular_blob_map(repo,candidate,_RESTORED_NOTIFICATION_PATHS)
    stable_paths = _RESTORED_NOTIFICATION_STABLE_PATHS
    stable_digest = _RESTORED_NOTIFICATION_STABLE_SHA256
    notice_digest = _NOTICE_PRODUCT_SHA256
    if proposed[_RESTORED_CLOCK_TEST_PATH] == _RESTORED_CLOCK_TEST_NEW_BLOB:
        # This single reviewed test blob is the only permitted stable delta.
        if (component[_RESTORED_CLOCK_TEST_PATH] != _RESTORED_CLOCK_TEST_OLD_BLOB
                or _product_digest(repo,_RESTORED_NOTIFICATION_COMPONENT,_NOTICE_PRODUCT_PATHS) != _NOTICE_PRODUCT_SHA256):
            raise ValueError('Restored notification reviewed original fixture blob bytes differ')
        stable_paths = stable_paths - {_RESTORED_CLOCK_TEST_PATH}
        stable_digest = _RESTORED_CLOCK_STABLE_SHA256
        notice_digest = _RESTORED_CLOCK_NOTICE_SHA256
    if (any(proposed[path] != component[path] for path in stable_paths)
            or any(proposed[path] != oid for path,oid in _RESTORED_NOTIFICATION_CORE_BLOBS.items())
            or _product_digest(repo,_RESTORED_NOTIFICATION_COMPONENT,_RESTORED_NOTIFICATION_STABLE_PATHS) != _RESTORED_NOTIFICATION_STABLE_SHA256
            or _product_digest(repo,candidate,_RESTORED_NOTIFICATION_STABLE_PATHS) != stable_digest
            or _product_digest(repo,candidate,_NOTICE_PRODUCT_PATHS) != notice_digest):
        raise ValueError('Restored notification reviewed product/core blob bytes differ')
    for path,oid in _RESTORED_NOTIFICATION_CORE_BLOBS.items():
        data = git(repo,'show',f'{candidate}:{path}')
        actual_oid = hashlib.sha1(b'blob '+str(len(data)).encode('ascii')+b'\0'+data).hexdigest()
        if actual_oid != oid:
            raise ValueError('Restored notification reviewed core blob object is missing or differs')
    for path in sorted(_NOTICE_DEFERRED_AND_DECODER_PATHS | acceptance.AUTH_FILES | {CONFIG}):
        if git(repo,'show',f'{candidate}:{path}') != git(repo,'show',f'{_RESTORED_NOTIFICATION_COMPONENT}:{path}'):
            raise ValueError('Restored notification changes authorization, decoder, UI or shared research')


# Supplemental source review only. No production, CI, owner or recovery authority.
_EARLY_PARENT = '511f03b18a52a3b3f1fdfa17c708c65af95543ff'
_EARLY_PARENT_TREE = 'acaea39bcdaebc456aa42ccb5b7569469a2e16d0'
_EARLY_PARENT_DIFF = '46c02b6a892ea77453c895e945ce29d098b083a13ce73c863b9c27d36a9061a9'
_EARLY_PARENT_REVIEW = '982f88cd6c59fcf4cdc1c2987d43878f13d35a7e335a49995c2d9917937874a1'
_EARLY_SOURCE = 'weak_early_beta/new_a/release_early_recovery.py'
_EARLY_TEST = 'tests/test_new_a_release_early_recovery.py'
_EARLY_REVIEWER = 'weak_early_beta/new_a/member_release_source_review.py'
_EARLY_REVIEW_TEST = 'tests/test_new_a_member_release_source_review.py'
_EARLY_ADDED = frozenset({_EARLY_SOURCE, _EARLY_TEST})
_EARLY_MODIFIED = frozenset({_EARLY_REVIEWER, _EARLY_REVIEW_TEST})
_EARLY_PATHS = _EARLY_ADDED | _EARLY_MODIFIED
# These are reviewed SOURCE bytes only; incomplete registrations MUST fail.
_EARLY_DATA_PINS = {
    _EARLY_SOURCE: 'c7d5419bddc1a4ec7f2db83d742ae826fc27f102c91bafd3328e8bc288823be6',
    _EARLY_TEST: '57ce9f35029bff8578f0b54d24f2f2a16faa9afde01e0935c7d232e1654fedd3',
    _EARLY_REVIEW_TEST: '001996ada89baeac81ca18cb09e11bbc97a7db06eb633884f35d92660fb89672',
}
_EARLY_SELF_TEMPLATE = 'f51c8982fa6ca243dfc41a7b069805d554ec7abd71861968f1b5eea1cb96939b'


def _early_require(condition, message):
    if not condition:
        raise ValueError('Early recovery source review: ' + message)


def _early_sha256(data):
    return hashlib.sha256(data).hexdigest()


def _early_git_oid(kind, data):
    return hashlib.sha1(kind + b' ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()


def _early_pinned_tree(repo, commit, parent):
    raw = git(repo, '--no-replace-objects', 'cat-file', 'commit', commit)
    header, separator, _ = raw.partition(b'\n\n')
    rows = header.split(b'\n')
    _early_require(separator and _early_git_oid(b'commit', raw) == commit, 'original commit bytes do not identify the requested commit')
    parents = [row[7:] for row in rows if row.startswith(b'parent ')]
    trees = [row[5:] for row in rows if row.startswith(b'tree ')]
    _early_require(parents == [parent.encode('ascii')], 'expected exactly one pinned parent')
    _early_require(len(trees) == 1 and re.fullmatch(rb'[0-9a-f]{40}', trees[0]) and trees[0] != b'0'*40, 'one full tree ID required')
    return trees[0].decode('ascii')


def _early_delta_rows(raw, old_blobs, new_blobs):
    parts = raw.split(b'\0')
    _early_require(len(parts) == 2*len(_EARLY_PATHS)+1 and parts[-1] == b'', 'exact four complete file records required')
    out = {}
    for meta, name in zip(parts[:-1:2], parts[1:-1:2], strict=True):
        path = name.decode('utf-8')
        fields = meta.split(b' ')
        _early_require(path in _EARLY_PATHS and path not in out and len(fields) == 5, 'unexpected, duplicate or malformed path')
        _early_require(fields[3] == new_blobs[path].encode('ascii'), 'after blob is not the actual registered file')
        if path in _EARLY_ADDED:
            expected = [b':000000', b'100644', b'0'*40, fields[3], b'A']
        else:
            expected = [b':100644', b'100644', old_blobs[path].encode('ascii'), fields[3], b'M']
        _early_require(fields == expected and fields[2] != fields[3], 'exact A/M status, mode and full pre/post blob IDs required')
        out[path] = fields[3].decode('ascii')
    _early_require(set(out) == _EARLY_PATHS, 'incomplete incremental scope')
    return out


def _early_hash_files(payloads):
    _early_require(set(payloads) == _EARLY_PATHS and set(_EARLY_DATA_PINS) == _EARLY_PATHS - {_EARLY_REVIEWER},
                   'exact four source files and three data pins required')
    _early_require(all(isinstance(p, str) and re.fullmatch(r'[0-9a-f]{64}',p) and p != '0'*64
                       for p in [*_EARLY_DATA_PINS.values(), _EARLY_SELF_TEMPLATE]), 'unregistered source bytes')
    digests = {p: _early_sha256(data) for p, data in payloads.items()}
    _early_require(all(digests[p] == pin for p, pin in _EARLY_DATA_PINS.items()), 'reviewed product or tests changed')
    # Avoid the self-hash cycle: omit only the 64 known hex digits on ONE exact
    # assignment line. Compare to the independently pinned verifier, not a value
    # parsed from the candidate. The external native scope must separately bind
    # the FULL raw reviewer blob, the full NEXT commit/tree and BOTH diff hashes.
    line = b"\n_EARLY_SELF_TEMPLATE = '" + _EARLY_SELF_TEMPLATE.encode('ascii') + b"'\n"
    replacement = b"\n_EARLY_SELF_TEMPLATE = '" + b'0'*64 + b"'\n"
    own = payloads[_EARLY_REVIEWER]
    _early_require(own.count(line) == 1 and _early_sha256(own.replace(line,replacement,1)) == _EARLY_SELF_TEMPLATE,
                   'independently reviewed checker source changed')
    return dict(sorted(digests.items()))


def _early_source_report(repo, baseline, candidate):
    from os import environ
    from .files import digest
    _early_require(baseline == _RESTORED_NOTIFICATION_BASELINE and candidate not in {baseline, _EARLY_PARENT},
                   'distinct original baseline, historical parent and NEXT source required')
    _early_require('GIT_REPLACE_REF_BASE' not in environ and not git(repo,'--no-replace-objects','for-each-ref','--format=%(refname)','refs/replace'),
                   'source review requires original unreplaced Git objects')
    _early_require(_early_pinned_tree(repo, _EARLY_PARENT, baseline) == _EARLY_PARENT_TREE, 'historical parent tree changed')
    tree = _early_pinned_tree(repo, candidate, _EARLY_PARENT)
    _early_require(tree != _EARLY_PARENT_TREE, 'empty retagged successor is not a release fix')
    predecessor = review_member_release_source(repo, baseline, _EARLY_PARENT)
    _early_require(predecessor['schema'] == RESTORED_NOTICE_REVIEW_SCHEMA and predecessor['accepted_owner_source'] == baseline
        and predecessor['candidate_source'] == _EARLY_PARENT and predecessor['reviewed_diff_sha256'] == _EARLY_PARENT_DIFF
        and digest(predecessor) == _EARLY_PARENT_REVIEW, 'full historical 44-path source review must match its original')
    old_blobs = _regular_blob_map(repo, _EARLY_PARENT, _EARLY_MODIFIED)
    new_blobs = _regular_blob_map(repo, candidate, _EARLY_PATHS)
    raw = git(repo, '--no-replace-objects', *path_delta(_EARLY_PARENT, candidate))
    _early_delta_rows(raw, old_blobs, new_blobs)
    data = {p: git(repo, '--no-replace-objects', 'cat-file', 'blob', oid) for p, oid in new_blobs.items()}
    _early_require(all(_early_git_oid(b'blob', b) == new_blobs[p] for p,b in data.items()), 'actual new blob bytes differ')
    hashes = _early_hash_files(data)
    diff = _early_sha256(git(repo,'--no-replace-objects', *review_delta(baseline, candidate)))
    inc = _early_sha256(git(repo,'--no-replace-objects', *review_delta(_EARLY_PARENT, candidate)))
    _early_require(diff != _EARLY_PARENT_DIFF, 'new full-index review must differ from the old one')
    # Restore-schema dispatch stays intact in the ordinary-acceptance stack.
    # Provenance is supplemental, not a grant of native or runtime authority.
    return {**predecessor, 'candidate_source': candidate, 'reviewed_diff_sha256': diff,
        'incremental_source_review': {'kind':'EARLY_RECOVERY_CONTRACT_AFTER_RESTORED_NOTIFICATION_V1',
            'reviewed_parent': _EARLY_PARENT, 'reviewed_parent_tree': _EARLY_PARENT_TREE,
            'reviewed_parent_review_sha256': _EARLY_PARENT_REVIEW,
            'candidate_tree': tree, 'incremental_diff_sha256': inc,
            'changed_paths': sorted(_EARLY_PATHS), 'blob_ids': dict(sorted(new_blobs.items())),
            'blob_sha256': hashes}}



# Exact next source-only notification duration review. Parent retains all
# independently reviewed original notification/restoration and early recovery.
_DURATION_PARENT = '476a2a77ded824fcd9dc7dba74c74d636eb7ee5f'
_DURATION_PARENT_TREE = '6be6f64932671ede2245d427aebf5bc98736f55e'
_DURATION_PARENT_REVIEW = 'f572bf533c3c0be05e03afedaade8785c0a14ab038c49cfa141b654b9237c1a1'
_DURATION_PARENT_DIFF = '43d1aeb7dc2395245ae3f3475cfe2f9a933b539ebf5b980be76c276f1b90d295'
_DURATION_ADDED = frozenset({'weak_early_beta/new_a/one_time_notification_window.py','tests/test_new_a_one_time_notification_window.py'})
_DURATION_MODIFIED = frozenset({_EARLY_REVIEWER,'weak_early_beta/new_a/release_maintenance.py','weak_early_beta/new_a/member_release_continuity.py'})
_DURATION_PATHS = _DURATION_ADDED | _DURATION_MODIFIED
_DURATION_DATA_PINS = {'weak_early_beta/new_a/one_time_notification_window.py': '39c121d7f55cbf5fc73f3bc133b832270712aac7c0b2b2e3e4a34796cc6fba6c', 'weak_early_beta/new_a/release_maintenance.py': 'd949a90de9b7d71140bedba4d96d0000816c46919d6264f81ac3294bbf248e4a', 'weak_early_beta/new_a/member_release_continuity.py': '44e57cce2a851e4247dfd0cc4641e105643dd3a4cbbb0276bfc328936b83baaa', 'tests/test_new_a_one_time_notification_window.py': '601cd9d0e79c2598070b8b363bb216787ddf9fc817c2198fe09e056249f384b4'}
_DURATION_SELF_TEMPLATE = '4ac76aca206a63c54f68db0416946a626671d83ee300e9c87739583760e5c7c8'

def _duration_source_report(repo, baseline, candidate):
    from os import environ
    from .files import digest
    def require(value,message):
        if not value:raise ValueError('Exact new-duration source review: '+message)
    require(baseline==_RESTORED_NOTIFICATION_BASELINE and candidate not in {baseline,_EARLY_PARENT,_DURATION_PARENT},'exact distinct accepted old and reviewed parent required')
    require('GIT_REPLACE_REF_BASE' not in environ and not git(repo,'--no-replace-objects','for-each-ref','--format=%(refname)','refs/replace'),'review requires original unreplaced objects')
    require(_early_pinned_tree(repo,_DURATION_PARENT,_EARLY_PARENT)==_DURATION_PARENT_TREE,'exact previous actual candidate parent changed')
    tree=_early_pinned_tree(repo,candidate,_DURATION_PARENT)
    require(tree!=_DURATION_PARENT_TREE,'new actual source required, not old CI retag')
    parent=review_member_release_source(repo,baseline,_DURATION_PARENT)
    require(parent['schema']==RESTORED_NOTICE_REVIEW_SCHEMA and parent['accepted_owner_source']==baseline
        and parent['candidate_source']==_DURATION_PARENT and parent['reviewed_diff_sha256']==_DURATION_PARENT_DIFF
        and digest(parent)==_DURATION_PARENT_REVIEW,'exact previous 46-path source review changed')
    old_blobs=_regular_blob_map(repo,_DURATION_PARENT,_DURATION_MODIFIED)
    new_blobs=_regular_blob_map(repo,candidate,_DURATION_PATHS)
    raw=git(repo,'--no-replace-objects',*path_delta(_DURATION_PARENT,candidate))
    parts=raw.split(b'\0');require(len(parts)==2*len(_DURATION_PATHS)+1 and parts[-1]==b'','exact full five-path incremental scope required')
    seen=set()
    for meta,name in zip(parts[:-1:2],parts[1:-1:2],strict=True):
        path=name.decode('utf8');require(path in _DURATION_PATHS and path not in seen,'unexpected duplicate or changed source path')
        fields=meta.split(b' ');actual=new_blobs[path].encode('ascii')
        want=([b':000000',b'100644',b'0'*40,actual,b'A'] if path in _DURATION_ADDED else
              [b':100644',b'100644',old_blobs[path].encode('ascii'),actual,b'M'])
        require(fields==want and fields[2]!=actual,'actual regular-file and complete before/after blob required')
        seen.add(path)
    require(seen==_DURATION_PATHS,'incremental source path omitted')
    payloads={p:git(repo,'--no-replace-objects','cat-file','blob',oid) for p,oid in new_blobs.items()}
    require(all(_early_git_oid(b'blob',data)==new_blobs[p] for p,data in payloads.items()),'actual immutable blob raw bytes differ')
    hashes={p:_early_sha256(data) for p,data in payloads.items()}
    require(set(_DURATION_DATA_PINS)==_DURATION_PATHS-{_EARLY_REVIEWER} and all(hashes[p]==pin for p,pin in _DURATION_DATA_PINS.items()),'actual independently frozen duration source/test bytes differ')
    own=payloads[_EARLY_REVIEWER]
    line=b"\n_DURATION_SELF_TEMPLATE = '"+_DURATION_SELF_TEMPLATE.encode('ascii')+b"'\n"
    replace=b"\n_DURATION_SELF_TEMPLATE = '"+b'0'*64+b"'\n"
    require(own.count(line)==1 and _early_sha256(own.replace(line,replace,1))==_DURATION_SELF_TEMPLATE,'new independently frozen exact verifier source changed')
    parent_raw=git(repo,'--no-replace-objects',*path_delta(baseline,_DURATION_PARENT)).split(b'\0')
    cumulative_raw=git(repo,'--no-replace-objects',*path_delta(baseline,candidate)).split(b'\0')
    require(parent_raw[-1]==b'' and len(parent_raw)==93 and cumulative_raw[-1]==b'' and len(cumulative_raw)==99,
            'exact previous 46 and cumulative 49 path raw records required')
    parent_paths={p.decode('utf8') for p in parent_raw[1:-1:2]}
    cumul={p.decode('utf8') for p in cumulative_raw[1:-1:2]}
    require(len(parent_paths)==46 and len(cumul)==49 and cumul==parent_paths|_DURATION_PATHS,
            'new cumulative path set must preserve complete previous scope plus exact three new paths')
    full=_early_sha256(git(repo,'--no-replace-objects',*review_delta(baseline,candidate)))
    inc=_early_sha256(git(repo,'--no-replace-objects',*review_delta(_DURATION_PARENT,candidate)))
    require(full!=_DURATION_PARENT_DIFF,'exact new full reviewed source required')
    return {**parent,'candidate_source':candidate,'reviewed_diff_sha256':full,
         'incremental_source_review':{'kind':'EXACT_ONE_TIME_NOTIFICATION_DURATION_AFTER_EARLY_RECOVERY_V1',
         'reviewed_parent':_DURATION_PARENT,'reviewed_parent_tree':_DURATION_PARENT_TREE,
         'reviewed_parent_review_sha256':_DURATION_PARENT_REVIEW,'candidate_tree':tree,
         'incremental_diff_sha256':inc,'changed_paths':sorted(_DURATION_PATHS),
         'blob_ids':dict(sorted(new_blobs.items())),'blob_sha256':dict(sorted(hashes.items()))}}

def _member_successor(repo, baseline, candidate):
    if baseline == _NOTICE_BASELINE:
        _check_notice_successor(repo, baseline, candidate)
        schema = NOTICE_REVIEW_SCHEMA
    elif baseline == _CONTINUITY_BASELINE:
        if not re.fullmatch(r'[a-f0-9]{64}', _CONTINUITY_PRODUCT_SHA256 or ''):
            raise ValueError('Continuity product bytes are not pinned')
        header = git(repo, '--no-replace-objects', 'cat-file', 'commit', candidate).partition(b'\n\n')[0]
        if [line for line in header.split(b'\n') if line.startswith(b'parent ')] == [b'parent '+_EARLY_PARENT.encode()]:
            return _early_source_report(repo, baseline, candidate)
        if [line for line in header.split(b'\n') if line.startswith(b'parent ')] == [b'parent '+_DURATION_PARENT.encode()]:
            return _duration_source_report(repo, baseline, candidate)
        if [line for line in header.split(b'\n') if line.startswith(b'parent ')] != [b'parent '+baseline.encode()]:
            raise ValueError('Continuity requires the exact single Git parent')
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_CONTINUITY_ADDITIONS | _INTERNAL_CONTINUITY_ADDITIONS | _RESTORED_NOTIFICATION_ADDITIONS)
        if paths == _RESTORED_NOTIFICATION_PATHS:
            _check_restored_notification_successor(repo,baseline,candidate)
            schema = RESTORED_NOTICE_REVIEW_SCHEMA
        elif paths == _INTERNAL_CONTINUITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            if not re.fullmatch(r'[a-f0-9]{64}',_INTERNAL_CONTINUITY_PRODUCT_SHA256 or '') or _product_digest(repo,candidate,_INTERNAL_CONTINUITY_PRODUCT_PATHS) != _INTERNAL_CONTINUITY_PRODUCT_SHA256:
                raise ValueError('Internal continuity differs from the exact reviewed bytes')
            schema = INTERNAL_CONTINUITY_REVIEW_SCHEMA
        elif paths == _CONTINUITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            if _product_digest(repo, candidate, _CONTINUITY_PRODUCT_PATHS) != _CONTINUITY_PRODUCT_SHA256:
                raise ValueError('Continuity differs from the reviewed bytes')
            schema = CONTINUITY_REVIEW_SCHEMA
        else:
            raise ValueError('Continuity differs from the exact reviewed source scope')
    elif baseline == _MARKET_CALENDAR_BASELINE:
        if (not _MARKET_CALENDAR_PRODUCT_PATHS or not _MARKET_CALENDAR_ADDITIONS < _MARKET_CALENDAR_PRODUCT_PATHS
                or _MARKET_CALENDAR_PRODUCT_PATHS & (_SUCCESSOR_REVIEW_PATHS | acceptance.AUTH_FILES | {CONFIG})
                or not re.fullmatch(r"[a-f0-9]{64}", _MARKET_CALENDAR_PRODUCT_SHA256 or "")):
            raise ValueError("Market calendar product bytes are not pinned")
        header = git(repo, "--no-replace-objects", "cat-file", "commit", candidate).partition(b"\n\n")[0]
        if [line for line in header.split(b"\n") if line.startswith(b"parent ")] != [b"parent " + baseline.encode()]:
            raise ValueError("Market calendar requires the exact single Git parent")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_MARKET_CALENDAR_ADDITIONS)
        if paths != _MARKET_CALENDAR_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Market calendar successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _MARKET_CALENDAR_PRODUCT_PATHS) != _MARKET_CALENDAR_PRODUCT_SHA256:
            raise ValueError("Market calendar successor differs from the reviewed bytes")
        schema = MARKET_CALENDAR_REVIEW_SCHEMA
    elif baseline == _LIVE_VIEW_BASELINE:
        if (not _LIVE_VIEW_PRODUCT_PATHS or CONFIG not in _LIVE_VIEW_PRODUCT_PATHS
                or not _LIVE_VIEW_ADDITIONS or not _LIVE_VIEW_ADDITIONS < _LIVE_VIEW_PRODUCT_PATHS
                or len(acceptance.AUTH_FILES) != 7 or len(_SUCCESSOR_REVIEW_PATHS) != 4
                or _LIVE_VIEW_PRODUCT_PATHS & (_SUCCESSOR_REVIEW_PATHS | acceptance.AUTH_FILES)
                or not re.fullmatch(r"[a-f0-9]{64}", _LIVE_VIEW_PRODUCT_SHA256 or "")):
            raise ValueError("Live view product bytes are not pinned")
        scope = hashlib.sha256()
        for path in sorted(_LIVE_VIEW_PRODUCT_PATHS):
            scope.update((b"A" if path in _LIVE_VIEW_ADDITIONS else b"M") + b"\0" + path.encode() + b"\0")
        if scope.hexdigest() != "ec99db57f5712db5f4b0418db363ed027181bf4eae107efd672fb732a9695f8b":
            raise ValueError("Live view source inventory is not pinned")
        header = git(repo, "--no-replace-objects", "cat-file", "commit", candidate).partition(b"\n\n")[0]
        parents = [line for line in header.split(b"\n") if line.startswith(b"parent ")]
        if parents != [b"parent " + baseline.encode("ascii")]:
            raise ValueError("Live view requires the exact single Git parent")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_LIVE_VIEW_ADDITIONS)
        if paths != _LIVE_VIEW_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Live view successor differs from the exact reviewed source scope")
        added = git(repo, "diff", "--name-only", "--diff-filter=A", "--no-renames", baseline, candidate, "--")
        if added.decode().splitlines() != sorted(_LIVE_VIEW_ADDITIONS):
            raise ValueError("Live view requires the exact new regular files")
        if _product_digest(repo, candidate, _LIVE_VIEW_PRODUCT_PATHS) != _LIVE_VIEW_PRODUCT_SHA256:
            raise ValueError("Live view successor differs from the reviewed bytes")
        schema = LIVE_VIEW_REVIEW_SCHEMA
    elif baseline == _NOTIFICATION_RESUME_BASELINE:
        if (not _NOTIFICATION_RESUME_PRODUCT_PATHS or len(_NOTIFICATION_RESUME_PRODUCT_PATHS) != 18
                or _NOTIFICATION_RESUME_ADDITIONS != frozenset()
                or _NOTIFICATION_RESUME_PRODUCT_PATHS & (_SUCCESSOR_REVIEW_PATHS | acceptance.AUTH_FILES | {
                    CONFIG, "weak-early-beta-gate/member-state-migrations/0001_member_state.sql",
                    "weak-early-beta-gate/member-migrations/0008_new_a_push_self_tests.sql"})
                or not re.fullmatch(r"[a-f0-9]{64}", _NOTIFICATION_RESUME_PRODUCT_SHA256 or "")):
            raise ValueError("Notification resume product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _NOTIFICATION_RESUME_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Notification resume successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _NOTIFICATION_RESUME_PRODUCT_PATHS) != _NOTIFICATION_RESUME_PRODUCT_SHA256:
            raise ValueError("Notification resume successor differs from the reviewed bytes")
        schema = NOTIFICATION_RESUME_REVIEW_SCHEMA
    elif baseline == _STATE_STORAGE_BASELINE:
        if (len(_STATE_STORAGE_PRODUCT_PATHS) != 22 or CONFIG not in _STATE_STORAGE_PRODUCT_PATHS
                or _STATE_STORAGE_ADDITIONS != {"weak-early-beta-gate/member-state-migrations/0001_member_state.sql"}
                or not _STATE_STORAGE_ADDITIONS <= _STATE_STORAGE_PRODUCT_PATHS
                or _STATE_STORAGE_PRODUCT_PATHS & (_SUCCESSOR_REVIEW_PATHS | acceptance.AUTH_FILES)
                or not re.fullmatch(r"[a-f0-9]{64}", _STATE_STORAGE_PRODUCT_SHA256 or "")):
            raise ValueError("State storage product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_STATE_STORAGE_ADDITIONS)
        if paths != _STATE_STORAGE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("State storage successor differs from the exact reviewed source scope")
        added = git(repo, "diff", "--name-only", "--diff-filter=A", "--no-renames", baseline, candidate, "--")
        if added.decode().splitlines() != sorted(_STATE_STORAGE_ADDITIONS):
            raise ValueError("State storage migration must be the only new regular file")
        if _product_digest(repo, candidate, _STATE_STORAGE_PRODUCT_PATHS) != _STATE_STORAGE_PRODUCT_SHA256:
            raise ValueError("State storage successor differs from the reviewed bytes")
        schema = STATE_STORAGE_REVIEW_SCHEMA
    elif baseline == _FILTER_CONTROLS_BASELINE:
        if (not _FILTER_CONTROLS_PRODUCT_PATHS or not _FILTER_CONTROLS_ADDITIONS
                or not _FILTER_CONTROLS_ADDITIONS <= _FILTER_CONTROLS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _FILTER_CONTROLS_PRODUCT_SHA256 or "")):
            raise ValueError("Filter controls product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_FILTER_CONTROLS_ADDITIONS)
        if paths != _FILTER_CONTROLS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Filter controls successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FILTER_CONTROLS_PRODUCT_PATHS) != _FILTER_CONTROLS_PRODUCT_SHA256:
            raise ValueError("Filter controls successor differs from the reviewed bytes")
        schema = FILTER_CONTROLS_REVIEW_SCHEMA
    elif baseline == _EVENT_DISPLAY_BASELINE:
        if (not _EVENT_DISPLAY_PRODUCT_PATHS or not _EVENT_DISPLAY_ADDITIONS
                or not _EVENT_DISPLAY_ADDITIONS <= _EVENT_DISPLAY_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _EVENT_DISPLAY_PRODUCT_SHA256 or "")):
            raise ValueError("Event display product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_EVENT_DISPLAY_ADDITIONS)
        if paths != _EVENT_DISPLAY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Event display successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _EVENT_DISPLAY_PRODUCT_PATHS) != _EVENT_DISPLAY_PRODUCT_SHA256:
            raise ValueError("Event display successor differs from the reviewed bytes")
        schema = EVENT_DISPLAY_REVIEW_SCHEMA
    elif baseline == _EVENT_FILTER_BASELINE:
        if (not _EVENT_FILTER_PRODUCT_PATHS or not _EVENT_FILTER_ADDITIONS
                or not _EVENT_FILTER_ADDITIONS <= _EVENT_FILTER_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _EVENT_FILTER_PRODUCT_SHA256 or "")):
            raise ValueError("Event filter product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_EVENT_FILTER_ADDITIONS)
        if paths != _EVENT_FILTER_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Event filter successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _EVENT_FILTER_PRODUCT_PATHS) != _EVENT_FILTER_PRODUCT_SHA256:
            raise ValueError("Event filter successor differs from the reviewed bytes")
        schema = EVENT_FILTER_REVIEW_SCHEMA
    elif baseline == _EVIDENCE_DATA_BASELINE:
        if (not _EVIDENCE_DATA_PRODUCT_PATHS or not _EVIDENCE_DATA_ADDITIONS
                or not _EVIDENCE_DATA_ADDITIONS <= _EVIDENCE_DATA_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _EVIDENCE_DATA_PRODUCT_SHA256 or "")):
            raise ValueError("Evidence data product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_EVIDENCE_DATA_ADDITIONS)
        if paths != _EVIDENCE_DATA_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Evidence data successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _EVIDENCE_DATA_PRODUCT_PATHS) != _EVIDENCE_DATA_PRODUCT_SHA256:
            raise ValueError("Evidence data successor differs from the reviewed bytes")
        schema = EVIDENCE_DATA_REVIEW_SCHEMA
    elif baseline == _RETAINED_RUNTIME_BASELINE:
        if (not _RETAINED_RUNTIME_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _RETAINED_RUNTIME_PRODUCT_SHA256 or "")):
            raise ValueError("Retained runtime product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _RETAINED_RUNTIME_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Retained runtime successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _RETAINED_RUNTIME_PRODUCT_PATHS) != _RETAINED_RUNTIME_PRODUCT_SHA256:
            raise ValueError("Retained runtime successor differs from the reviewed bytes")
        schema = RETAINED_RUNTIME_REVIEW_SCHEMA
    elif baseline == _VISIBLE_BY_BASELINE:
        if (not _VISIBLE_BY_PRODUCT_PATHS or not _VISIBLE_BY_ADDITIONS
                or not _VISIBLE_BY_ADDITIONS <= _VISIBLE_BY_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _VISIBLE_BY_PRODUCT_SHA256 or "")):
            raise ValueError("Historical visibility product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_VISIBLE_BY_ADDITIONS)
        if paths != _VISIBLE_BY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Historical visibility successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _VISIBLE_BY_PRODUCT_PATHS) != _VISIBLE_BY_PRODUCT_SHA256:
            raise ValueError("Historical visibility successor differs from the reviewed bytes")
        schema = VISIBLE_BY_REVIEW_SCHEMA
    elif baseline == _INDIVIDUAL_HTML_PUBLICATION_BASELINE:
        if (not _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS
                or not _INDIVIDUAL_HTML_PUBLICATION_ADDITIONS <= _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_SHA256 or "")):
            raise ValueError("Individual HTML publication product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate,
                                 allowed_additions=_INDIVIDUAL_HTML_PUBLICATION_ADDITIONS)
        if paths != _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Individual HTML publication successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_PATHS) != _INDIVIDUAL_HTML_PUBLICATION_PRODUCT_SHA256:
            raise ValueError("Individual HTML publication successor differs from the reviewed bytes")
        schema = INDIVIDUAL_HTML_PUBLICATION_REVIEW_SCHEMA
    elif baseline == _MONTHLY_SIZING_BASELINE:
        if (not _MONTHLY_SIZING_PRODUCT_PATHS or not _MONTHLY_SIZING_ADDITIONS
                or not _MONTHLY_SIZING_ADDITIONS <= _MONTHLY_SIZING_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _MONTHLY_SIZING_PRODUCT_SHA256 or "")):
            raise ValueError("Monthly sizing product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_MONTHLY_SIZING_ADDITIONS)
        if paths != _MONTHLY_SIZING_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Monthly sizing successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _MONTHLY_SIZING_PRODUCT_PATHS) != _MONTHLY_SIZING_PRODUCT_SHA256:
            raise ValueError("Monthly sizing successor differs from the reviewed bytes")
        schema = MONTHLY_SIZING_REVIEW_SCHEMA
    elif baseline == _RESEARCH_PROCEDURE_BASELINE:
        if (not _RESEARCH_PROCEDURE_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _RESEARCH_PROCEDURE_PRODUCT_SHA256 or "")):
            raise ValueError("Shared research procedure product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _RESEARCH_PROCEDURE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Shared research procedure successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _RESEARCH_PROCEDURE_PRODUCT_PATHS) != _RESEARCH_PROCEDURE_PRODUCT_SHA256:
            raise ValueError("Shared research procedure successor differs from the reviewed bytes")
        schema = RESEARCH_PROCEDURE_REVIEW_SCHEMA
    elif baseline == _HISTORY_CAPACITY_BASELINE:
        if (not _HISTORY_CAPACITY_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _HISTORY_CAPACITY_PRODUCT_SHA256 or "")):
            raise ValueError("Historical publication capacity product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HISTORY_CAPACITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Historical publication capacity successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HISTORY_CAPACITY_PRODUCT_PATHS) != _HISTORY_CAPACITY_PRODUCT_SHA256:
            raise ValueError("Historical publication capacity successor differs from the reviewed bytes")
        schema = HISTORY_CAPACITY_REVIEW_SCHEMA
    elif baseline == _DIVIDEND_BADGE_BASELINE:
        if (not _DIVIDEND_BADGE_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _DIVIDEND_BADGE_PRODUCT_SHA256 or "")):
            raise ValueError("Dividend badge product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _DIVIDEND_BADGE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Dividend badge successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DIVIDEND_BADGE_PRODUCT_PATHS) != _DIVIDEND_BADGE_PRODUCT_SHA256:
            raise ValueError("Dividend badge successor differs from the reviewed bytes")
        schema = DIVIDEND_BADGE_REVIEW_SCHEMA
    elif baseline == _DIVIDEND_LABEL_BASELINE:
        if (not _DIVIDEND_LABEL_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _DIVIDEND_LABEL_PRODUCT_SHA256 or "")):
            raise ValueError("Dividend label product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _DIVIDEND_LABEL_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Dividend label successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DIVIDEND_LABEL_PRODUCT_PATHS) != _DIVIDEND_LABEL_PRODUCT_SHA256:
            raise ValueError("Dividend label successor differs from the reviewed bytes")
        schema = DIVIDEND_LABEL_REVIEW_SCHEMA
    elif baseline == _DIVIDEND_PAYMENT_BASELINE:
        if (not _DIVIDEND_PAYMENT_PRODUCT_PATHS or not _DIVIDEND_PAYMENT_ADDITIONS
                or not _DIVIDEND_PAYMENT_ADDITIONS <= _DIVIDEND_PAYMENT_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _DIVIDEND_PAYMENT_PRODUCT_SHA256 or "")):
            raise ValueError("Dividend payment product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_DIVIDEND_PAYMENT_ADDITIONS)
        if paths != _DIVIDEND_PAYMENT_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Dividend payment successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DIVIDEND_PAYMENT_PRODUCT_PATHS) != _DIVIDEND_PAYMENT_PRODUCT_SHA256:
            raise ValueError("Dividend payment successor differs from the reviewed bytes")
        schema = DIVIDEND_PAYMENT_REVIEW_SCHEMA
    elif baseline == _XML_PUBLICATION_BASELINE:
        if (not _XML_PUBLICATION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _XML_PUBLICATION_PRODUCT_SHA256 or "")):
            raise ValueError("XML publication product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate,
                                 allowed_additions=("scripts/windows/test-issuer-xml-chain.mjs",))
        if paths != _XML_PUBLICATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("XML publication successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _XML_PUBLICATION_PRODUCT_PATHS) != _XML_PUBLICATION_PRODUCT_SHA256:
            raise ValueError("XML publication successor differs from the reviewed bytes")
        schema = XML_PUBLICATION_REVIEW_SCHEMA
    elif baseline == _EIR_INSTALLATION_BASELINE:
        if (not _EIR_INSTALLATION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _EIR_INSTALLATION_PRODUCT_SHA256 or "")):
            raise ValueError("EIR installation product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _EIR_INSTALLATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("EIR installation successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _EIR_INSTALLATION_PRODUCT_PATHS) != _EIR_INSTALLATION_PRODUCT_SHA256:
            raise ValueError("EIR installation successor differs from the reviewed bytes")
        schema = EIR_INSTALLATION_REVIEW_SCHEMA
    elif baseline == _RESEARCH_AND_OWNER_AUTH_BASELINE:
        if (not _RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _RESEARCH_AND_OWNER_AUTH_PRODUCT_SHA256 or "")):
            raise ValueError("Research and owner auth product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_RESEARCH_AND_OWNER_AUTH_ADDITIONS)
        if paths != _RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Research and owner auth successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _RESEARCH_AND_OWNER_AUTH_PRODUCT_PATHS) != _RESEARCH_AND_OWNER_AUTH_PRODUCT_SHA256:
            raise ValueError("Research and owner auth successor differs from the reviewed bytes")
        schema = RESEARCH_AND_OWNER_AUTH_REVIEW_SCHEMA
    elif baseline == _ZERO_UPDATE_NOTIFICATION_BASELINE:
        if (not _ZERO_UPDATE_NOTIFICATION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _ZERO_UPDATE_NOTIFICATION_PRODUCT_SHA256 or "")):
            raise ValueError("Zero update notification product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_ZERO_UPDATE_NOTIFICATION_ADDITIONS)
        if paths != _ZERO_UPDATE_NOTIFICATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Zero update notification successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _ZERO_UPDATE_NOTIFICATION_PRODUCT_PATHS) != _ZERO_UPDATE_NOTIFICATION_PRODUCT_SHA256:
            raise ValueError("Zero update notification successor differs from the reviewed bytes")
        schema = ZERO_UPDATE_NOTIFICATION_REVIEW_SCHEMA
    elif baseline == _SCROLL_POSITION_BASELINE:
        if (not _SCROLL_POSITION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _SCROLL_POSITION_PRODUCT_SHA256 or "")):
            raise ValueError("Scroll position product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _SCROLL_POSITION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Scroll position successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _SCROLL_POSITION_PRODUCT_PATHS) != _SCROLL_POSITION_PRODUCT_SHA256:
            raise ValueError("Scroll position successor differs from the reviewed bytes")
        schema = SCROLL_POSITION_REVIEW_SCHEMA
    elif baseline == _PRICE_LABELS_BASELINE:
        if (not _PRICE_LABELS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _PRICE_LABELS_PRODUCT_SHA256 or "")):
            raise ValueError("Price labels product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _PRICE_LABELS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Price labels successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PRICE_LABELS_PRODUCT_PATHS) != _PRICE_LABELS_PRODUCT_SHA256:
            raise ValueError("Price labels successor differs from the reviewed bytes")
        schema = PRICE_LABELS_REVIEW_SCHEMA
    elif baseline == _MEMBER_LINKS_BASELINE:
        if (not _MEMBER_LINKS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _MEMBER_LINKS_PRODUCT_SHA256 or "")):
            raise ValueError("Member links product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _MEMBER_LINKS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Member links successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _MEMBER_LINKS_PRODUCT_PATHS) != _MEMBER_LINKS_PRODUCT_SHA256:
            raise ValueError("Member links successor differs from the reviewed bytes")
        schema = MEMBER_LINKS_REVIEW_SCHEMA
    elif baseline == _DEFENSIVE_LIMITS_BASELINE:
        if (not _DEFENSIVE_LIMITS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _DEFENSIVE_LIMITS_PRODUCT_SHA256 or "")):
            raise ValueError("Defensive limits product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _DEFENSIVE_LIMITS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Defensive limits successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DEFENSIVE_LIMITS_PRODUCT_PATHS) != _DEFENSIVE_LIMITS_PRODUCT_SHA256:
            raise ValueError("Defensive limits successor differs from the reviewed bytes")
        schema = DEFENSIVE_LIMITS_REVIEW_SCHEMA
    elif baseline == _SHARED_ORDER_CAP_BASELINE:
        if (not _SHARED_ORDER_CAP_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _SHARED_ORDER_CAP_PRODUCT_SHA256 or "")):
            raise ValueError("Shared order cap product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _SHARED_ORDER_CAP_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Shared order cap successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _SHARED_ORDER_CAP_PRODUCT_PATHS) != _SHARED_ORDER_CAP_PRODUCT_SHA256:
            raise ValueError("Shared order cap successor differs from the reviewed bytes")
        schema = SHARED_ORDER_CAP_REVIEW_SCHEMA
    elif baseline == _CARD_DETAILS_BASELINE:
        if (not _CARD_DETAILS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _CARD_DETAILS_PRODUCT_SHA256 or "")):
            raise ValueError("Card details product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CARD_DETAILS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Card details successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CARD_DETAILS_PRODUCT_PATHS) != _CARD_DETAILS_PRODUCT_SHA256:
            raise ValueError("Card details successor differs from the reviewed bytes")
        schema = CARD_DETAILS_REVIEW_SCHEMA
    elif baseline == _LATE_NOTIFICATIONS_BASELINE:
        if (not _LATE_NOTIFICATIONS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _LATE_NOTIFICATIONS_PRODUCT_SHA256 or "")):
            raise ValueError("Late notifications product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_LATE_NOTIFICATIONS_ADDITIONS)
        if paths != _LATE_NOTIFICATIONS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Late notifications successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _LATE_NOTIFICATIONS_PRODUCT_PATHS) != _LATE_NOTIFICATIONS_PRODUCT_SHA256:
            raise ValueError("Late notifications successor differs from the reviewed bytes")
        schema = LATE_NOTIFICATIONS_REVIEW_SCHEMA
    elif baseline == _KAKAKU_OFFICIAL_HTML_BASELINE:
        if (not _KAKAKU_OFFICIAL_HTML_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _KAKAKU_OFFICIAL_HTML_PRODUCT_SHA256 or "")):
            raise ValueError("Kakaku official HTML product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _KAKAKU_OFFICIAL_HTML_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Kakaku official HTML successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _KAKAKU_OFFICIAL_HTML_PRODUCT_PATHS) != _KAKAKU_OFFICIAL_HTML_PRODUCT_SHA256:
            raise ValueError("Kakaku official HTML successor differs from the reviewed bytes")
        schema = KAKAKU_OFFICIAL_HTML_REVIEW_SCHEMA
    elif baseline == _NEXT_SESSION_EXITS_BASELINE:
        if (not _NEXT_SESSION_EXITS_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _NEXT_SESSION_EXITS_PRODUCT_SHA256 or "")):
            raise ValueError("Next-session exit notice reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_NEXT_SESSION_EXITS_ADDITIONS)
        if paths != _NEXT_SESSION_EXITS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Next-session exit notice successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _NEXT_SESSION_EXITS_PRODUCT_PATHS) != _NEXT_SESSION_EXITS_PRODUCT_SHA256:
            raise ValueError("Next-session exit notice successor differs from the reviewed bytes")
        schema = NEXT_SESSION_EXITS_REVIEW_SCHEMA
    elif baseline == _FUJICCO_EVIDENCE_BASELINE:
        if (not _FUJICCO_EVIDENCE_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _FUJICCO_EVIDENCE_PRODUCT_SHA256 or "")):
            raise ValueError("Fujicco evidence reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUJICCO_EVIDENCE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Fujicco evidence successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FUJICCO_EVIDENCE_PRODUCT_PATHS) != _FUJICCO_EVIDENCE_PRODUCT_SHA256:
            raise ValueError("Fujicco evidence successor differs from the reviewed bytes")
        schema = FUJICCO_EVIDENCE_REVIEW_SCHEMA
    elif baseline == _CHRISTMAS_BETA_EXTENSION_BASELINE:
        if (not _CHRISTMAS_BETA_EXTENSION_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _CHRISTMAS_BETA_EXTENSION_PRODUCT_SHA256 or "")):
            raise ValueError("Christmas beta extension reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CHRISTMAS_BETA_EXTENSION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Christmas beta extension successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CHRISTMAS_BETA_EXTENSION_PRODUCT_PATHS) != _CHRISTMAS_BETA_EXTENSION_PRODUCT_SHA256:
            raise ValueError("Christmas beta extension successor differs from the reviewed bytes")
        schema = CHRISTMAS_BETA_EXTENSION_REVIEW_SCHEMA
    elif baseline == _CHRISTMAS_BETA_BASELINE:
        if (not _CHRISTMAS_BETA_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _CHRISTMAS_BETA_PRODUCT_SHA256 or "")):
            raise ValueError("Christmas beta reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CHRISTMAS_BETA_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Christmas beta successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CHRISTMAS_BETA_PRODUCT_PATHS) != _CHRISTMAS_BETA_PRODUCT_SHA256:
            raise ValueError("Christmas beta successor differs from the reviewed bytes")
        schema = CHRISTMAS_BETA_REVIEW_SCHEMA
    elif baseline == _DISCLOSURE_REPAIR_BASELINE:
        if (not _DISCLOSURE_REPAIR_PRODUCT_PATHS
                or not re.fullmatch(r"[a-f0-9]{64}", _DISCLOSURE_REPAIR_PRODUCT_SHA256 or "")):
            raise ValueError("Disclosure repair reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_DISCLOSURE_REPAIR_ADDITIONS)
        if paths != _DISCLOSURE_REPAIR_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Disclosure repair successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DISCLOSURE_REPAIR_PRODUCT_PATHS) != _DISCLOSURE_REPAIR_PRODUCT_SHA256:
            raise ValueError("Disclosure repair successor differs from the reviewed bytes")
        schema = DISCLOSURE_REPAIR_REVIEW_SCHEMA
    elif baseline == _PREMIUM_FORMAT_BASELINE:
        if not _PREMIUM_FORMAT_PRODUCT_PATHS or not re.fullmatch(r"[a-f0-9]{64}", _PREMIUM_FORMAT_PRODUCT_SHA256 or ""):
            raise ValueError("Premium format reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_PREMIUM_FORMAT_ADDITIONS)
        if paths != _PREMIUM_FORMAT_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Premium format successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PREMIUM_FORMAT_PRODUCT_PATHS) != _PREMIUM_FORMAT_PRODUCT_SHA256:
            raise ValueError("Premium format successor differs from the reviewed bytes")
        schema = PREMIUM_FORMAT_REVIEW_SCHEMA
    elif baseline == _CHILD_LOG_BASELINE:
        if not _CHILD_LOG_PRODUCT_PATHS or _CHILD_LOG_PRODUCT_SHA256 is None:
            raise ValueError("Child log reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CHILD_LOG_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Child log successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CHILD_LOG_PRODUCT_PATHS) != _CHILD_LOG_PRODUCT_SHA256:
            raise ValueError("Child log successor differs from the reviewed bytes")
        schema = CHILD_LOG_REVIEW_SCHEMA
    elif baseline == _PURCHASE_BASELINE:
        if not _PURCHASE_PRODUCT_PATHS or _PURCHASE_PRODUCT_SHA256 is None:
            raise ValueError("Direct purchase reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _PURCHASE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Direct purchase successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PURCHASE_PRODUCT_PATHS) != _PURCHASE_PRODUCT_SHA256:
            raise ValueError("Direct purchase successor differs from the reviewed bytes")
        schema = PURCHASE_REVIEW_SCHEMA
    elif baseline == _HELP_INTRO_BASELINE:
        if not _HELP_INTRO_PRODUCT_PATHS or _HELP_INTRO_PRODUCT_SHA256 is None:
            raise ValueError("Help intro reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HELP_INTRO_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Help intro successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HELP_INTRO_PRODUCT_PATHS) != _HELP_INTRO_PRODUCT_SHA256:
            raise ValueError("Help intro successor differs from the reviewed bytes")
        schema = HELP_INTRO_REVIEW_SCHEMA
    elif baseline == _DAILY_UI_BASELINE:
        if not _DAILY_UI_PRODUCT_PATHS or _DAILY_UI_PRODUCT_SHA256 is None:
            raise ValueError("Daily UI reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_DAILY_UI_ADDITIONS)
        if paths != _DAILY_UI_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Daily UI successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _DAILY_UI_PRODUCT_PATHS) != _DAILY_UI_PRODUCT_SHA256:
            raise ValueError("Daily UI successor differs from the reviewed bytes")
        schema = DAILY_UI_REVIEW_SCHEMA
    elif baseline == _FONT_SIZE_BASELINE:
        if not _FONT_SIZE_PRODUCT_PATHS or _FONT_SIZE_PRODUCT_SHA256 is None:
            raise ValueError("Font size reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FONT_SIZE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Font size successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FONT_SIZE_PRODUCT_PATHS) != _FONT_SIZE_PRODUCT_SHA256:
            raise ValueError("Font size successor differs from the reviewed bytes")
        schema = FONT_SIZE_REVIEW_SCHEMA
    elif baseline == _ANALYSIS_BEFORE_PUBLICATION_BASELINE:
        if not _ANALYSIS_BEFORE_PUBLICATION_PRODUCT_PATHS or _ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256 is None:
            raise ValueError("Analysis-before-publication reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_ANALYSIS_BEFORE_PUBLICATION_ADDITIONS)
        if paths != _ANALYSIS_BEFORE_PUBLICATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Analysis-before-publication successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _ANALYSIS_BEFORE_PUBLICATION_PRODUCT_PATHS) != _ANALYSIS_BEFORE_PUBLICATION_PRODUCT_SHA256:
            raise ValueError("Analysis-before-publication successor differs from the reviewed bytes")
        schema = ANALYSIS_BEFORE_PUBLICATION_REVIEW_SCHEMA
    elif baseline == _ISSUER_DATE_AND_CACHE_NAMES_BASELINE:
        if not _ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_PATHS or _ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256 is None:
            raise ValueError("Issuer date and cache names reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_ISSUER_DATE_AND_CACHE_NAMES_ADDITIONS)
        if paths != _ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Issuer date and cache names successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_PATHS) != _ISSUER_DATE_AND_CACHE_NAMES_PRODUCT_SHA256:
            raise ValueError("Issuer date and cache names successor differs from the reviewed bytes")
        schema = ISSUER_DATE_AND_CACHE_NAMES_REVIEW_SCHEMA
    elif baseline == _LOADING_PERFORMANCE_BASELINE:
        if not _LOADING_PERFORMANCE_PRODUCT_PATHS or _LOADING_PERFORMANCE_PRODUCT_SHA256 is None:
            raise ValueError("Loading performance reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _LOADING_PERFORMANCE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Loading performance successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _LOADING_PERFORMANCE_PRODUCT_PATHS) != _LOADING_PERFORMANCE_PRODUCT_SHA256:
            raise ValueError("Loading performance successor differs from the reviewed bytes")
        schema = LOADING_PERFORMANCE_REVIEW_SCHEMA
    elif baseline == _HOLDING_CARDS_BASELINE:
        if not _HOLDING_CARDS_PRODUCT_PATHS or _HOLDING_CARDS_PRODUCT_SHA256 is None:
            raise ValueError("Holding cards reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HOLDING_CARDS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Holding cards successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HOLDING_CARDS_PRODUCT_PATHS) != _HOLDING_CARDS_PRODUCT_SHA256:
            raise ValueError("Holding cards successor differs from the reviewed bytes")
        schema = HOLDING_CARDS_REVIEW_SCHEMA
    elif baseline == _VERIFIED_FUNDAMENTAL_ORIGINALS_BASELINE:
        if not _VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS or _VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256 is None:
            raise ValueError("Verified fundamental originals reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_VERIFIED_FUNDAMENTAL_ORIGINALS_ADDITIONS)
        if paths != _VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Verified fundamental originals successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_PATHS) != _VERIFIED_FUNDAMENTAL_ORIGINALS_PRODUCT_SHA256:
            raise ValueError("Verified fundamental originals successor differs from the reviewed bytes")
        schema = VERIFIED_FUNDAMENTAL_ORIGINALS_REVIEW_SCHEMA
    elif baseline == _LABEL_CONTRAST_BASELINE:
        if not _LABEL_CONTRAST_PRODUCT_PATHS or _LABEL_CONTRAST_PRODUCT_SHA256 is None:
            raise ValueError("Label contrast reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _LABEL_CONTRAST_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Label contrast successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _LABEL_CONTRAST_PRODUCT_PATHS) != _LABEL_CONTRAST_PRODUCT_SHA256:
            raise ValueError("Label contrast successor differs from the reviewed bytes")
        schema = LABEL_CONTRAST_REVIEW_SCHEMA
    elif baseline == _COMPACT_WATCH_CARDS_BASELINE:
        if not _COMPACT_WATCH_CARDS_PRODUCT_PATHS or _COMPACT_WATCH_CARDS_PRODUCT_SHA256 is None:
            raise ValueError("Compact watch cards reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _COMPACT_WATCH_CARDS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Compact watch cards successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _COMPACT_WATCH_CARDS_PRODUCT_PATHS) != _COMPACT_WATCH_CARDS_PRODUCT_SHA256:
            raise ValueError("Compact watch cards successor differs from the reviewed bytes")
        schema = COMPACT_WATCH_CARDS_REVIEW_SCHEMA
    elif baseline == _STATIC_STOCK_LAYOUT_BASELINE:
        if not _STATIC_STOCK_LAYOUT_PRODUCT_PATHS or _STATIC_STOCK_LAYOUT_PRODUCT_SHA256 is None:
            raise ValueError("Static stock layout reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _STATIC_STOCK_LAYOUT_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Static stock layout successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _STATIC_STOCK_LAYOUT_PRODUCT_PATHS) != _STATIC_STOCK_LAYOUT_PRODUCT_SHA256:
            raise ValueError("Static stock layout successor differs from the reviewed bytes")
        schema = STATIC_STOCK_LAYOUT_REVIEW_SCHEMA
    elif baseline == _HISTORY_DISPLAY_BASELINE:
        if _HISTORY_DISPLAY_PRODUCT_SHA256 is None:
            raise ValueError("History display reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HISTORY_DISPLAY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("History display successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HISTORY_DISPLAY_PRODUCT_PATHS) != _HISTORY_DISPLAY_PRODUCT_SHA256:
            raise ValueError("History display successor differs from the reviewed bytes")
        schema = HISTORY_DISPLAY_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_COVERAGE_COMPATIBILITY_BASELINE:
        if _FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_SHA256 is None:
            raise ValueError("Fundamental coverage compatibility reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Fundamental coverage compatibility successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_PATHS) != _FUNDAMENTAL_COVERAGE_COMPATIBILITY_PRODUCT_SHA256:
            raise ValueError("Fundamental coverage compatibility successor differs from the reviewed bytes")
        schema = FUNDAMENTAL_COVERAGE_COMPATIBILITY_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_RELIABILITY_BASELINE:
        if not _FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS or _FUNDAMENTAL_RELIABILITY_PRODUCT_SHA256 is None:
            raise ValueError("Fundamental reliability reviewed product bytes are not pinned")
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_FUNDAMENTAL_RELIABILITY_ADDITIONS)
        if paths != _FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Fundamental reliability successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_RELIABILITY_PRODUCT_PATHS) != _FUNDAMENTAL_RELIABILITY_PRODUCT_SHA256:
            raise ValueError("Fundamental reliability successor differs from the reviewed bytes")
        schema = FUNDAMENTAL_RELIABILITY_REVIEW_SCHEMA
    elif baseline == _PORTFOLIO_ASSETS_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_PORTFOLIO_ASSETS_ADDITIONS)
        if paths != _PORTFOLIO_ASSETS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Portfolio assets successor differs from the exact reviewed source scope")
        if _PORTFOLIO_ASSETS_PRODUCT_SHA256 is None:
            raise ValueError("Portfolio assets reviewed product bytes are not pinned")
        if _product_digest(repo, candidate, _PORTFOLIO_ASSETS_PRODUCT_PATHS) != _PORTFOLIO_ASSETS_PRODUCT_SHA256:
            raise ValueError("Portfolio assets successor differs from the reviewed bytes")
        schema = PORTFOLIO_ASSETS_REVIEW_SCHEMA
    elif baseline == _CAPITAL_CUTOFF_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_CAPITAL_CUTOFF_ADDITIONS)
        if paths != _CAPITAL_CUTOFF_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Capital cutoff successor differs from the exact reviewed source scope")
        if _CAPITAL_CUTOFF_PRODUCT_SHA256 is None:
            raise ValueError("Capital cutoff reviewed product bytes are not pinned")
        if _product_digest(repo, candidate, _CAPITAL_CUTOFF_PRODUCT_PATHS) != _CAPITAL_CUTOFF_PRODUCT_SHA256:
            raise ValueError("Capital cutoff successor differs from the reviewed bytes")
        schema = CAPITAL_CUTOFF_REVIEW_SCHEMA
    elif baseline == _APPEND_FUNDAMENTAL_RECOVERY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_APPEND_FUNDAMENTAL_RECOVERY_ADDITIONS)
        if paths != _APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Append fundamental recovery successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_PATHS) != _APPEND_FUNDAMENTAL_RECOVERY_PRODUCT_SHA256:
            raise ValueError("Append fundamental recovery successor differs from the reviewed bytes")
        schema = APPEND_FUNDAMENTAL_RECOVERY_REVIEW_SCHEMA
    elif baseline == _CANDIDATE_CARD_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CANDIDATE_CARD_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Candidate card successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CANDIDATE_CARD_PRODUCT_PATHS) != _CANDIDATE_CARD_PRODUCT_SHA256:
            raise ValueError("Candidate card successor differs from the reviewed bytes")
        schema = CANDIDATE_CARD_REVIEW_SCHEMA
    elif baseline == _APPEND_SOURCE_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_APPEND_SOURCE_ADDITIONS)
        if paths != _APPEND_SOURCE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Append source successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _APPEND_SOURCE_PRODUCT_PATHS) != _APPEND_SOURCE_PRODUCT_SHA256:
            raise ValueError("Append source successor differs from the reviewed bytes")
        schema = APPEND_SOURCE_REVIEW_SCHEMA
    elif baseline == _FREE_HISTORY_PARITY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=("weak-early-beta-gate/src/new-a-completed-history.ts",))
        if paths != _FREE_HISTORY_PARITY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Free history parity successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FREE_HISTORY_PARITY_PRODUCT_PATHS) != _FREE_HISTORY_PARITY_PRODUCT_SHA256:
            raise ValueError("Free history parity successor differs from the reviewed bytes")
        schema = FREE_HISTORY_PARITY_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_CONTINUATION_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUNDAMENTAL_CONTINUATION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud fundamental-continuation successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_CONTINUATION_PRODUCT_PATHS) != _FUNDAMENTAL_CONTINUATION_PRODUCT_SHA256:
            raise ValueError("Cloud fundamental-continuation successor differs from the reviewed bytes")
        schema = FUNDAMENTAL_CONTINUATION_REVIEW_SCHEMA
    elif baseline == _HELP_LABEL_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HELP_LABEL_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud help-label successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HELP_LABEL_PRODUCT_PATHS) != _HELP_LABEL_PRODUCT_SHA256:
            raise ValueError("Cloud help-label successor differs from the reviewed bytes")
        schema = HELP_LABEL_REVIEW_SCHEMA
    elif baseline == _PUBLICATION_FIRST_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _PUBLICATION_FIRST_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud publication-first successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PUBLICATION_FIRST_PRODUCT_PATHS) != _PUBLICATION_FIRST_PRODUCT_SHA256:
            raise ValueError("Cloud publication-first successor differs from the reviewed bytes")
        schema = PUBLICATION_FIRST_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_BATCH_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_FUNDAMENTAL_BATCH_ENTRY_ADDITIONS)
        if paths == _FUNDAMENTAL_BATCH_ENTRY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            product_paths, product_sha = _FUNDAMENTAL_BATCH_ENTRY_PRODUCT_PATHS, _FUNDAMENTAL_BATCH_ENTRY_PRODUCT_SHA256
        elif paths == _FUNDAMENTAL_BATCH_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            product_paths, product_sha = _FUNDAMENTAL_BATCH_PRODUCT_PATHS, _FUNDAMENTAL_BATCH_PRODUCT_SHA256
        else:
            raise ValueError("Cloud fundamental batch successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, product_paths) != product_sha:
            raise ValueError("Cloud fundamental batch successor differs from the reviewed bytes")
        schema = FUNDAMENTAL_BATCH_REVIEW_SCHEMA
    elif baseline == _MEMBER_READY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _MEMBER_READY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud published generation successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _MEMBER_READY_PRODUCT_PATHS) != _MEMBER_READY_PRODUCT_SHA256:
            raise ValueError("Cloud published generation successor differs from the reviewed bytes")
        schema = MEMBER_READY_REVIEW_SCHEMA
    elif baseline == _HOLD_HEADING_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _HOLD_HEADING_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud hold heading successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _HOLD_HEADING_PRODUCT_PATHS) != _HOLD_HEADING_PRODUCT_SHA256:
            raise ValueError("Cloud hold heading successor differs from the reviewed bytes")
        schema = HOLD_HEADING_REVIEW_SCHEMA
    elif baseline == _SOURCE_BASELINE_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_SOURCE_BASELINE_ADDITIONS)
        if paths != _SOURCE_BASELINE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud source baseline successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _SOURCE_BASELINE_PRODUCT_PATHS) != _SOURCE_BASELINE_PRODUCT_SHA256:
            raise ValueError("Cloud source baseline successor differs from the reviewed bytes")
        schema = SOURCE_BASELINE_REVIEW_SCHEMA
    elif baseline == _SETTLED_HISTORY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _SETTLED_HISTORY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud settled history successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _SETTLED_HISTORY_PRODUCT_PATHS) != _SETTLED_HISTORY_PRODUCT_SHA256:
            raise ValueError("Cloud settled history successor differs from the reviewed bytes")
        schema = SETTLED_HISTORY_REVIEW_SCHEMA
    elif baseline == _CARD_EDITORIAL_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_CARD_EDITORIAL_ADDITIONS)
        if paths != _CARD_EDITORIAL_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud card editorial successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CARD_EDITORIAL_PRODUCT_PATHS) != _CARD_EDITORIAL_PRODUCT_SHA256:
            raise ValueError("Cloud card editorial successor differs from the reviewed bytes")
        schema = CARD_EDITORIAL_REVIEW_SCHEMA
    elif baseline == _PUBLICATION_RECOVERY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _PUBLICATION_RECOVERY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud member publication recovery successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PUBLICATION_RECOVERY_PRODUCT_PATHS) != _PUBLICATION_RECOVERY_PRODUCT_SHA256:
            raise ValueError("Cloud member publication recovery successor differs from the reviewed bytes")
        schema = PUBLICATION_RECOVERY_REVIEW_SCHEMA
    elif baseline == _CARD_DISPLAY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CARD_DISPLAY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud card display successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _CARD_DISPLAY_PRODUCT_PATHS) != _CARD_DISPLAY_PRODUCT_SHA256:
            raise ValueError("Cloud card display successor differs from the reviewed bytes")
        schema = CARD_DISPLAY_REVIEW_SCHEMA
    elif baseline == _PREMIUM_RUNTIME_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_PREMIUM_RUNTIME_ADDITIONS)
        if paths != _PREMIUM_RUNTIME_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud Premium runtime successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PREMIUM_RUNTIME_PRODUCT_PATHS) != _PREMIUM_RUNTIME_PRODUCT_SHA256:
            raise ValueError("Cloud Premium runtime successor differs from the reviewed bytes")
        schema = PREMIUM_RUNTIME_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_RETENTION_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUNDAMENTAL_RETENTION_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud fundamental retention successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_RETENTION_PRODUCT_PATHS) != _FUNDAMENTAL_RETENTION_PRODUCT_SHA256:
            raise ValueError("Cloud fundamental retention successor differs from the reviewed bytes")
        schema = FUNDAMENTAL_RETENTION_REVIEW_SCHEMA
    elif baseline == _PREMIUM_LEGACY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_PREMIUM_LEGACY_ADDITIONS)
        if paths != _PREMIUM_LEGACY_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud Premium legacy successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _PREMIUM_LEGACY_PRODUCT_PATHS) != _PREMIUM_LEGACY_PRODUCT_SHA256:
            raise ValueError("Cloud Premium legacy successor differs from the reviewed bytes")
        schema = PREMIUM_LEGACY_REVIEW_SCHEMA
    elif baseline == _APPROVAL_TIMEOUT_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_APPROVAL_TIMEOUT_ADDITIONS)
        if paths != _APPROVAL_TIMEOUT_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud approval-timeout successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _APPROVAL_TIMEOUT_PRODUCT_PATHS) != _APPROVAL_TIMEOUT_PRODUCT_SHA256:
            raise ValueError("Cloud approval-timeout successor differs from the reviewed bytes")
        schema = APPROVAL_TIMEOUT_REVIEW_SCHEMA
    elif baseline == _SETTLED_PRICE_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_SETTLED_PRICE_ADDITIONS)
        if paths != _SETTLED_PRICE_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud settled-price successor differs from the exact reviewed source scope")
        if _product_digest(repo, candidate, _SETTLED_PRICE_PRODUCT_PATHS) != _SETTLED_PRICE_PRODUCT_SHA256:
            raise ValueError("Cloud settled-price successor differs from the reviewed bytes")
        schema = SETTLED_PRICE_REVIEW_SCHEMA
    elif baseline == _FREE_COMPLETED_ANALYTICS_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=(_FREE_COMPLETED_ANALYTICS_CALENDAR,))
        if paths != _FREE_COMPLETED_ANALYTICS_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS | {CONFIG}:
            raise ValueError("Free completed history and analytics differ from the reviewed source scope")
        if _product_digest(repo, candidate, _FREE_COMPLETED_ANALYTICS_PRODUCT_PATHS) != _FREE_COMPLETED_ANALYTICS_PRODUCT_SHA256:
            raise ValueError("Free completed history and analytics differ from the reviewed bytes")
        schema = FREE_COMPLETED_ANALYTICS_REVIEW_SCHEMA
    elif baseline == _ENTRY_NOTICE_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths == _ENTRY_NOTICE_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            if _product_digest(repo, candidate, _ENTRY_NOTICE_PRODUCT_PATHS) != _ENTRY_NOTICE_PRODUCT_SHA256:
                raise ValueError("Cloud entry notice successor differs from the reviewed bytes")
            schema = ENTRY_NOTICE_REVIEW_SCHEMA
        elif paths == _FIXED_TRIAL_FEE_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            if _product_digest(repo, candidate, _FIXED_TRIAL_FEE_PRODUCT_PATHS) != _FIXED_TRIAL_FEE_PRODUCT_SHA256:
                raise ValueError("Fixed Cloud trial fee successor differs from the reviewed bytes")
            schema = FIXED_TRIAL_FEE_REVIEW_SCHEMA
        elif paths == _FIXED_TRIAL_FEE_AUDIT_REPAIR_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            if _product_digest(repo, candidate, _FIXED_TRIAL_FEE_AUDIT_REPAIR_PATHS) != _FIXED_TRIAL_FEE_AUDIT_REPAIR_SHA256:
                raise ValueError("Fixed Cloud trial fee acceptance audit repair differs from the reviewed bytes")
            schema = FIXED_TRIAL_FEE_REVIEW_SCHEMA
        else:
            raise ValueError("Cloud entry notice or fixed trial fee successor differs from the reviewed scope")
    elif baseline == _SHARED_DEFAULTS_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _SHARED_DEFAULTS_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            raise ValueError("Shared Cloud defaults successor differs from the reviewed scope")
        if _product_digest(repo, candidate, _SHARED_DEFAULTS_PRODUCT_PATHS) != _SHARED_DEFAULTS_PRODUCT_SHA256:
            raise ValueError("Shared Cloud defaults successor differs from the reviewed bytes")
        schema = SHARED_DEFAULTS_REVIEW_SCHEMA
    elif baseline == _LOADING_AND_ZERO_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _LOADING_AND_ZERO_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            raise ValueError("Cloud loading and zero-line successor differs from the reviewed scope")
        if _product_digest(repo, candidate, _LOADING_AND_ZERO_PRODUCT_PATHS) != _LOADING_AND_ZERO_PRODUCT_SHA256:
            raise ValueError("Cloud loading and zero-line successor differs from the reviewed bytes")
        schema = LOADING_AND_ZERO_REVIEW_SCHEMA
    elif baseline == _UNIFIED_MEMBER_UI_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _UNIFIED_MEMBER_UI_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            raise ValueError("Unified member UI successor differs from the reviewed scope")
        if _product_digest(repo, candidate, _UNIFIED_MEMBER_UI_PRODUCT_PATHS) != _UNIFIED_MEMBER_UI_PRODUCT_SHA256:
            raise ValueError("Unified member UI successor differs from the reviewed bytes")
        schema = UNIFIED_MEMBER_UI_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_INLINE_LINKS_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_FUNDAMENTAL_INLINE_LINKS_ADDITIONS)
        if paths != _FUNDAMENTAL_INLINE_LINKS_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            raise ValueError("Fundamental link successor differs from the reviewed product and test scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_INLINE_LINKS_PRODUCT_PATHS) != _FUNDAMENTAL_INLINE_LINKS_PRODUCT_SHA256:
            raise ValueError("Fundamental link successor differs from the reviewed product and test bytes")
        schema = FUNDAMENTAL_INLINE_LINKS_REVIEW_SCHEMA
    elif baseline == _CLOUD_OWNER_REFERENCE_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_CLOUD_OWNER_REFERENCE_ADDITIONS)
        if paths != _CLOUD_OWNER_REFERENCE_PRODUCT_PATHS | _CLOUD_OWNER_REFERENCE_REVIEW_PATHS:
            raise ValueError("Cloud owner reference successor differs from the reviewed product or test scope")
        if _product_digest(repo, candidate, _CLOUD_OWNER_REFERENCE_PRODUCT_PATHS) != _CLOUD_OWNER_REFERENCE_PRODUCT_SHA256:
            raise ValueError("Cloud owner reference successor differs from the reviewed product or test bytes")
        schema = CLOUD_OWNER_REFERENCE_REVIEW_SCHEMA
    elif baseline == _CLOUD_UI_POLISH_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _CLOUD_UI_POLISH_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud UI polish successor differs from the reviewed product or test scope")
        if _product_digest(repo, candidate, _CLOUD_UI_POLISH_PRODUCT_PATHS) != _CLOUD_UI_POLISH_PRODUCT_SHA256:
            raise ValueError("Cloud UI polish successor differs from the reviewed product or test bytes")
        schema = CLOUD_UI_POLISH_REVIEW_SCHEMA
    elif baseline == _CLOUD_UI_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=_CLOUD_UI_ADDITIONS)
        if paths != _CLOUD_UI_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Cloud UI successor differs from the reviewed frontend or test scope")
        if _product_digest(repo, candidate, _CLOUD_UI_PRODUCT_PATHS) != _CLOUD_UI_PRODUCT_SHA256:
            raise ValueError("Cloud UI successor differs from the reviewed frontend or test bytes")
        schema = CLOUD_UI_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_IMPACT_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUNDAMENTAL_IMPACT_REVIEWED_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Fundamental impact successor differs from the reviewed frontend or test scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_IMPACT_REVIEWED_PATHS) != _FUNDAMENTAL_IMPACT_REVIEWED_SHA256:
            raise ValueError("Fundamental impact successor differs from the reviewed frontend or test bytes")
        schema = FUNDAMENTAL_IMPACT_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_POPUP_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        if paths != _FUNDAMENTAL_POPUP_REVIEWED_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Fundamental popup successor differs from the reviewed frontend or test scope")
        if _product_digest(repo, candidate, _FUNDAMENTAL_POPUP_REVIEWED_PATHS) != _FUNDAMENTAL_POPUP_REVIEWED_SHA256:
            raise ValueError("Fundamental popup successor differs from the reviewed frontend or test bytes")
        schema = FUNDAMENTAL_POPUP_REVIEW_SCHEMA
    elif baseline == _JOURNAL_BASELINE:
        paths = _successor_paths(repo, baseline, candidate)
        parents = git(repo, "show", "-s", "--format=%P", candidate).decode().split()
        if parents != [_JOURNAL_REVIEWED_RUNNER] or paths != _JOURNAL_PRODUCT_PATHS | _SUCCESSOR_REVIEW_PATHS:
            raise ValueError("Journal successor differs from the exact reviewed runner or release scope")
        if _product_digest(repo, candidate, _JOURNAL_PRODUCT_PATHS) != _JOURNAL_PRODUCT_SHA256:
            raise ValueError("Journal successor differs from the reviewed runner bytes")
        schema = JOURNAL_REVIEW_SCHEMA
    elif baseline == _ROLE_ONLY_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=(_ROLE_ONLY_MIGRATION,))
        _check_role_only_successor(repo, candidate, paths)
        schema = ROLE_ONLY_REVIEW_SCHEMA
    elif baseline == _FUNDAMENTAL_BASELINE:
        paths = _successor_paths(repo, baseline, candidate, allowed_additions=(_FUNDAMENTAL_MIGRATION,))
        _check_fundamental_successor(repo, candidate, paths)
        schema = FUNDAMENTAL_REVIEW_SCHEMA
    else:
        paths = _successor_paths(repo, baseline, candidate)
        if PRESENTATION in paths and not _COMPLETED_TIMING_DELTAS.keys() & paths:
            _check_presentation_successor(repo, baseline, candidate, paths)
            schema = PRESENTATION_REVIEW_SCHEMA
        else:
            _check_completed_timing_successor(repo, baseline, candidate, paths)
            schema = COMPLETED_TIMING_REVIEW_SCHEMA
    # Keep the full-index diff format of the already-issued presentation approval.
    delta = git(repo, *review_delta(baseline, candidate))
    return {
        "schema": schema,
        "accepted_owner_source": baseline,
        "candidate_source": candidate,
        "reviewed_diff_sha256": hashlib.sha256(delta).hexdigest(),
        "member_database_id": (LIVE_VIEW_BINDING if schema in {CONTINUITY_REVIEW_SCHEMA, INTERNAL_CONTINUITY_REVIEW_SCHEMA, NOTICE_REVIEW_SCHEMA, RESTORED_NOTICE_REVIEW_SCHEMA, LIVE_VIEW_REVIEW_SCHEMA, MARKET_CALENDAR_REVIEW_SCHEMA} else MEMBER_BINDING)["database_id"],
        "member_support_configured": True,
        "owner_only_gate_preserved": True,
        **({"member_audience": "role_only"} if schema in _ROLE_ONLY_SUCCESSOR_SCHEMAS else {}),
        **({"member_audience": "tiered"} if schema in TIERED_SUCCESSOR_SCHEMAS else {}),
        **({"reviewed_runner_commit": _JOURNAL_REVIEWED_RUNNER} if schema == JOURNAL_REVIEW_SCHEMA else {}),
        **({"transition_kind":"reviewed_worker", "unchanged_auth_sha256":
             hashlib.sha256(json.dumps({name:hashlib.sha256(git(repo,'show',f'{candidate}:{name}')).hexdigest()
                for name in sorted(acceptance.AUTH_FILES)},sort_keys=True,separators=(',',':')).encode()).hexdigest()}
           if schema in {CONTINUITY_REVIEW_SCHEMA, INTERNAL_CONTINUITY_REVIEW_SCHEMA, NOTICE_REVIEW_SCHEMA, RESTORED_NOTICE_REVIEW_SCHEMA} else {}),
        **({"internal_only":True,"frontend_blobs_unchanged":True,"shared_research_procedure_unchanged":True,
            "independent_detection_repair_component":_INTERNAL_REPAIR_COMPONENT}
           if schema == INTERNAL_CONTINUITY_REVIEW_SCHEMA else {}),
        **({'notification_only':True,'frontend_blobs_unchanged':True,'shared_research_procedure_unchanged':True,
            'notification_component_source':_NOTICE_COMPONENT,'notification_component_paths':sorted(_NOTICE_PRODUCT_PATHS)}
           if schema == NOTICE_REVIEW_SCHEMA else {}),
        **({'restored_continuity':True,'restoration_chain_required':True,
            'restoration_chain_schema':'NEW_A_NORMAL_RESTORATION_CHAIN_V1',
            'frontend_blobs_unchanged':True,'shared_research_procedure_unchanged':True,
            'notification_component_source':_NOTICE_COMPONENT,'notification_component_paths':sorted(_NOTICE_PRODUCT_PATHS),
            'internal_continuity_component_source':_NOTICE_BASELINE}
           if schema == RESTORED_NOTICE_REVIEW_SCHEMA else {}),
    }


def review_member_release_source(repo, baseline, candidate):
    """Review initial member support or one exact successor."""
    repo = Path(repo).resolve()
    if not all(re.fullmatch(r"[a-f0-9]{40}", value) for value in (baseline, candidate)) or baseline == candidate:
        raise ValueError("Distinct full commits required for member source review")
    if git(repo, "merge-base", baseline, candidate).decode().strip() != baseline:
        raise ValueError("Member source is not a descendant of the accepted owner source")

    before = {name: git(repo, "show", f"{baseline}:{name}") for name in sorted(acceptance.AUTH_FILES)}
    after = {name: git(repo, "show", f"{candidate}:{name}") for name in sorted(acceptance.AUTH_FILES)}
    changed = [name for name in before if before[name] != after[name]]
    baseline_config_bytes = git(repo, "show", f"{baseline}:{CONFIG}")
    candidate_config_bytes = git(repo, "show", f"{candidate}:{CONFIG}")
    common_config = json.loads(baseline_config_bytes)
    prior_members = [db for db in common_config["d1_databases"] if db.get("binding") == "CLOUD_MEMBER_DB"]
    if prior_members or "CLOUD_MEMBER_VIEW_ENABLED" in common_config["vars"]:
        exact_shared_owner_entry = (baseline == _CLOUD_UI_POLISH_BASELINE and changed == [ENTRY]
                                    and hashlib.sha256(after[ENTRY]).hexdigest() == _CLOUD_UI_POLISH_ENTRY_SHA256)
        exact_owner_reference_auth = (
            baseline == _CLOUD_OWNER_REFERENCE_BASELINE
            and {name: hashlib.sha256(after[name]).hexdigest() for name in changed} == _CLOUD_OWNER_REFERENCE_AUTH_SHA256
        )
        exact_unified_member_ui_entry = (baseline == _UNIFIED_MEMBER_UI_BASELINE and changed == [ENTRY]
                                         and hashlib.sha256(after[ENTRY]).hexdigest() == _UNIFIED_MEMBER_UI_ENTRY_SHA256)
        if changed and not (exact_shared_owner_entry or exact_owner_reference_auth or exact_unified_member_ui_entry):
            raise ValueError("Member successor changes existing Discord or owner authorization source")
        expected_config = baseline_config_bytes
        if baseline == _ROLE_ONLY_BASELINE:
            expected_config = unique_replace(expected_config, _ROLE_ONLY_CONFIG_LINE,
                                             _ROLE_ONLY_CONFIG_LINE + _ROLE_ONLY_AUDIENCE_LINE)
        elif baseline == _FREE_COMPLETED_ANALYTICS_BASELINE:
            expected_config = unique_replace(expected_config, _ROLE_ONLY_AUDIENCE_LINE, _TIERED_AUDIENCE_LINE)
        elif baseline == _LIVE_VIEW_BASELINE:
            expected_config = _live_view_config(baseline_config_bytes)
        elif baseline == _STATE_STORAGE_BASELINE:
            expected_config = _state_storage_config(baseline_config_bytes)
        if (expected_config != candidate_config_bytes or common_config.get("name") != acceptance.SERVICE
                or common_config["vars"].get("CLOUD_MEMBER_VIEW_ENABLED") != "true" or prior_members != [LIVE_VIEW_BINDING if baseline in {_CONTINUITY_BASELINE,_MARKET_CALENDAR_BASELINE,_NOTICE_BASELINE} else MEMBER_BINDING]):
            raise ValueError("Member successor changes the approved Worker configuration or member D1")
        if (baseline in {_JOURNAL_BASELINE, _FUNDAMENTAL_POPUP_BASELINE, _FUNDAMENTAL_IMPACT_BASELINE,
                         _CLOUD_UI_BASELINE, _CLOUD_UI_POLISH_BASELINE, _CLOUD_OWNER_REFERENCE_BASELINE,
                         _FUNDAMENTAL_INLINE_LINKS_BASELINE, _UNIFIED_MEMBER_UI_BASELINE, _LOADING_AND_ZERO_BASELINE,
                         _SHARED_DEFAULTS_BASELINE, _ENTRY_NOTICE_BASELINE}
                and common_config["vars"].get("CLOUD_MEMBER_AUDIENCE") != "role_only"):
            raise ValueError("Version-bound member successor requires the existing role-only audience")
        if (baseline in {_NOTICE_BASELINE, _MARKET_CALENDAR_BASELINE, _LIVE_VIEW_BASELINE, _NOTIFICATION_RESUME_BASELINE, _STATE_STORAGE_BASELINE, _FILTER_CONTROLS_BASELINE, _EVENT_DISPLAY_BASELINE, _EVENT_FILTER_BASELINE, _EVIDENCE_DATA_BASELINE, _RETAINED_RUNTIME_BASELINE, _VISIBLE_BY_BASELINE, _INDIVIDUAL_HTML_PUBLICATION_BASELINE, _MONTHLY_SIZING_BASELINE, _RESEARCH_PROCEDURE_BASELINE, _HISTORY_CAPACITY_BASELINE, _DIVIDEND_BADGE_BASELINE, _DIVIDEND_LABEL_BASELINE, _DIVIDEND_PAYMENT_BASELINE, _XML_PUBLICATION_BASELINE, _EIR_INSTALLATION_BASELINE, _SETTLED_PRICE_BASELINE, _APPROVAL_TIMEOUT_BASELINE, _PREMIUM_FORMAT_BASELINE,
                         _DISCLOSURE_REPAIR_BASELINE, _CHRISTMAS_BETA_BASELINE, _CHRISTMAS_BETA_EXTENSION_BASELINE,
                         _FUJICCO_EVIDENCE_BASELINE, _NEXT_SESSION_EXITS_BASELINE, _KAKAKU_OFFICIAL_HTML_BASELINE,
                         _RESEARCH_AND_OWNER_AUTH_BASELINE, _ZERO_UPDATE_NOTIFICATION_BASELINE, _SCROLL_POSITION_BASELINE, _PRICE_LABELS_BASELINE, _MEMBER_LINKS_BASELINE, _DEFENSIVE_LIMITS_BASELINE, _SHARED_ORDER_CAP_BASELINE, _CARD_DETAILS_BASELINE, _CHILD_LOG_BASELINE, _PURCHASE_BASELINE,
                         _HELP_INTRO_BASELINE, _PREMIUM_LEGACY_BASELINE,
                         _FUNDAMENTAL_RETENTION_BASELINE, _PREMIUM_RUNTIME_BASELINE, _CARD_DISPLAY_BASELINE,
                         _PUBLICATION_RECOVERY_BASELINE, _CARD_EDITORIAL_BASELINE, _SETTLED_HISTORY_BASELINE, _SOURCE_BASELINE_BASELINE, _HOLD_HEADING_BASELINE, _MEMBER_READY_BASELINE, _FUNDAMENTAL_BATCH_BASELINE, _PUBLICATION_FIRST_BASELINE, _HELP_LABEL_BASELINE, _FUNDAMENTAL_CONTINUATION_BASELINE, _FREE_HISTORY_PARITY_BASELINE, _APPEND_SOURCE_BASELINE, _CAPITAL_CUTOFF_BASELINE, _PORTFOLIO_ASSETS_BASELINE, _FUNDAMENTAL_RELIABILITY_BASELINE, _FUNDAMENTAL_COVERAGE_COMPATIBILITY_BASELINE, _HISTORY_DISPLAY_BASELINE, _STATIC_STOCK_LAYOUT_BASELINE, _COMPACT_WATCH_CARDS_BASELINE, _LABEL_CONTRAST_BASELINE, _VERIFIED_FUNDAMENTAL_ORIGINALS_BASELINE, _HOLDING_CARDS_BASELINE, _LOADING_PERFORMANCE_BASELINE, _ISSUER_DATE_AND_CACHE_NAMES_BASELINE}
                and common_config["vars"].get("CLOUD_MEMBER_AUDIENCE") != "tiered"):
            raise ValueError("Cloud successor requires the existing tiered audience")
        if (baseline == _NOTIFICATION_RESUME_BASELINE
                and hashlib.sha256(baseline_config_bytes).hexdigest() != _NOTIFICATION_RESUME_CONFIG_SHA256):
            raise ValueError("Notification resume requires the approved Worker configuration with member state")
        return _member_successor(repo, baseline, candidate)

    if changed != [ENTRY]:
        raise ValueError("Existing Discord or owner authorization code changed beyond the member fallback")
    expected = unique_replace(before[ENTRY], b"import { passiveObservationSink", (
        b"import {memberRouteCandidate} from './new-a-role-integration';\n"
        b"import { passiveObservationSink"
    ))
    expected = unique_replace(expected, b"    if (denied) return denied;", (
        b"    if (denied) return (await memberRouteCandidate(request, env, denied, operationalBuild)) ?? denied;"
    ))
    with_observer = unique_replace(expected, b"env, denied, operationalBuild))", b"env, denied, operationalBuild, ctx))")
    purchase_anchor = (
        b"    const denied = await ownerOnlyGate(request, env);\n"
        b"    if (denied) return (await memberRouteCandidate(request, env, denied, operationalBuild, ctx)) ?? denied;\n"
        b"    const pathname = new URL(request.url).pathname;"
    )
    variants = [expected, with_observer]
    if with_observer.count(purchase_anchor) == 1:
        variants.append(unique_replace(with_observer, purchase_anchor, (
            b"    const pathname = new URL(request.url).pathname;\n"
            b"    if (env.CLOUD_MEMBER_VIEW_ENABLED === 'true' && pathname === '/purchase' && ['GET', 'HEAD'].includes(request.method)) return sharedGate.fetch(request, env);\n"
            b"    const denied = await ownerOnlyGate(request, env);\n"
            b"    if (denied) return (await memberRouteCandidate(request, env, denied, operationalBuild, ctx)) ?? denied;"
        )))
    if after[ENTRY] not in variants:
        raise ValueError("Member fallback changes more than the existing owner-denial branch")

    candidate_config = json.loads(candidate_config_bytes)
    mode = candidate_config["vars"].pop("CLOUD_MEMBER_VIEW_ENABLED", None)
    databases = candidate_config["d1_databases"]
    member = [database for database in databases if database.get("binding") == "CLOUD_MEMBER_DB"]
    if mode not in ("true", "false") or member != [MEMBER_BINDING]:
        raise ValueError("Member mode or dedicated production D1 binding differs")
    candidate_config["d1_databases"] = [database for database in databases if database not in member]
    if candidate_config != common_config:
        raise ValueError("Candidate changes an existing production or preview binding or setting")

    paths = [*sorted(acceptance.AUTH_FILES), CONFIG, "weak-early-beta-gate/src/new-a-member-release.ts",
             "weak-early-beta-gate/src/new-a-role-facade.ts", "weak-early-beta-gate/src/new-a-role-integration.ts",
             "weak-early-beta-gate/src/new-a-member-services.ts", "weak-early-beta-gate/src/new-a-member-projection.ts",
             "weak-early-beta-gate/scripts/prepare-new-a-member-projection.cjs", "weak_early_beta/new_a/member_publisher.py",
             "weak-early-beta-gate/src/new-a-member-observation.ts",
             "weak-early-beta-gate/member-migrations/0003_new_a_member_response_observations.sql",
             "weak-early-beta-gate/member-migrations/0004_new_a_member_access_tiers.sql"]
    delta = git(repo, "diff", "--binary", baseline, candidate, "--", *paths)
    return {
        "schema": INITIAL_REVIEW_SCHEMA,
        "accepted_owner_source": baseline,
        "candidate_source": candidate,
        "reviewed_diff_sha256": hashlib.sha256(delta).hexdigest(),
        "member_database_id": member[0]["database_id"],
        "member_support_configured": mode == "true",
        "owner_only_gate_preserved": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--candidate", required=True)
    args = parser.parse_args()
    print(json.dumps(review_member_release_source(Path.cwd(), args.baseline, args.candidate)))
