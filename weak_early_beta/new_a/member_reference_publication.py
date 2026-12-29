"""Publish the shared display generated from the owner reference renderers."""
import hashlib
import json
import re
from pathlib import Path
import subprocess

from .files import file_sha, read
from .member_publisher import (
    _INSERT_MANIFEST, _INSERT_PART, _MANIFEST, _batches, _identity, _write_batches,
)


# The V11 display remains immutable. V12's unfiltered marker commits all four views.
SCHEMA = "NEW_A_MEMBER_REFERENCE_V12"
EVENT_FILTERS = (0, 1, 2, 3)
READY_INDEX = 10_000
MAX_VARIANT_BYTES = 512 * 1024
MAX_INDEX_BYTES = 1024 * 1024
HISTORY_INDEX = 'history.index'
MAX_PART_BYTES = 48 * 1024
CHUNK_CHARACTERS = 24_000
VARIANTS = {
    f"{page}.{preset}"
    for page in ("dashboard", "analytics")
    for preset in ("defensive", "medium", "return_priority")
}
DATA_VARIANTS = {"data.dashboard", "data.analytics"} | {
    "data.chart." + preset for preset in ("defensive", "medium", "return_priority")
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def describe(text):
    content = text.encode()
    return {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


def reference_identity(source, mask):
    require(type(mask) is int and mask in EVENT_FILTERS, "invalid reference event filter")
    return _identity(source) + "\n" + SCHEMA + (f"\nfilter={mask}" if mask else "")


def validated_display(value, source):
    source_identity = _identity(source)
    require(isinstance(value, dict) and set(value) == {"source", "variants", "filter"}
            and _identity(value["source"]) == source_identity
            and isinstance(value["variants"], dict), "shared reference display source differs")
    mask = value["filter"]
    require(type(mask) is int and mask in EVENT_FILTERS, "invalid reference event filter")
    items = set(value["variants"])
    fixed = VARIANTS | DATA_VARIANTS
    original = {item for item in items if re.fullmatch(r"history\.[1-9]\d{0,2}", item)}
    history_pages = len(original)
    expected = fixed | {f"history.{page}" for page in range(1, history_pages + 1)} | {HISTORY_INDEX}
    for preset in ("defensive", "medium", "return_priority"):
        prefix = "history.closed." + preset + "."
        pages = {item for item in items if item.startswith(prefix) and item != prefix + "index"}
        require(len(pages) <= 200, "completed history page limit differs")
        require(pages and prefix + "index" in items, "completed history index unavailable")
        expected |= {prefix + str(page) for page in range(1, len(pages) + 1)} | {prefix + "index"}
    require(1 <= history_pages <= 200 and items == expected, "shared reference display inventory differs")
    # Free references retain only rows settled at the requested operating level.
    # Their index must be derived from exactly those rows, without hidden names.
    for level, preset in enumerate(("defensive", "medium", "return_priority")):
        prefix = "history.closed." + preset + "."
        pages = sorted((item for item in items if item.startswith(prefix) and item != prefix + "index"),
                       key=lambda item: int(item.rsplit(".", 1)[1]))
        rows = [row for item in pages for row in json.loads(value["variants"][item])["rows"]]
        for row in rows:
            levels = row.get("levels", [])
            require(len(levels) == 3 and isinstance(levels[level][3], list)
                    and len(levels[level][3]) == 4, "unfinished Free history row")
            for trade in levels:
                require(len(trade) == 4 and (isinstance(trade[3], list) and len(trade[3]) == 4
                        or trade == ["UNFILLED", False, None, None]), "unfinished Free level disclosure")
        index = json.loads(value["variants"][prefix + "index"])
        require(set(index) == {"names", "rows"} and len(index["rows"]) == len(rows),
                "Free index differs from completed rows")
        referenced_names = set()
        for public, row in zip(index["rows"], rows):
            require(len(public) == 3 and public[:2] == [row["date"], row["symbol"]], "Free index identity differs")
            name = public[2]
            require((name is None and row["companyName"] is None)
                    or isinstance(name, int) and 0 <= name < len(index["names"])
                    and index["names"][name] == row["companyName"], "Free index name differs")
            if name is not None:
                referenced_names.add(name)
        require(referenced_names == set(range(len(index["names"]))), "Free index includes unreferenced names")
    parts = []
    variants = []
    for item, markup in sorted(value["variants"].items()):
        require(isinstance(markup, str) and markup, "invalid reference display")
        if item.endswith(".index"):
            index = json.loads(markup)
            require(set(index) == {"names", "rows"} and isinstance(index["names"], list)
                    and isinstance(index["rows"], list) and len(index["rows"]) <= 20000,
                    "reference history index differs")
        elif item.startswith("history."):
            history = json.loads(markup)
            require(set(history) == {"page", "rows"} and history["page"] == int(item.split(".")[-1])
                    and isinstance(history["rows"], list) and len(history["rows"]) <= 100
                    and (bool(history["rows"]) or history["page"] == 1),
                    "reference history and page inventory differ")
        elif item in DATA_VARIANTS:
            rows = json.loads(markup)
            limit = 3 if item == "data.analytics" else 1000 if item == "data.dashboard" else 3000
            require(isinstance(rows, list) and len(rows) <= limit and (item != "data.analytics" or len(rows) == 3),
                    "invalid shared reference data rows")
        else:
            require(markup.startswith("<"), "invalid reference display markup")
        descriptor = describe(markup)
        limit = MAX_INDEX_BYTES if item.endswith(".index") else MAX_VARIANT_BYTES
        require(descriptor["bytes"] <= limit, "shared reference display exceeds its byte limit")
        chunks = []
        offset = 0
        while offset < len(markup):
            # Bound the encoded JSON, including UTF-8 and escaping, without splitting a character.
            size = min(CHUNK_CHARACTERS, len(markup) - offset)
            while True:
                text = encode({"markup": markup[offset:offset + size]})
                part = describe(text)
                if part["bytes"] <= MAX_PART_BYTES:
                    break
                size //= 2
                require(size > 0, "shared reference display part exceeds its byte limit")
            chunks.append({"index": len(parts), **part})
            parts.append(text)
            offset += size
        require(len(chunks) <= 96, "reference display requires too many parts")
        variants.append({"item": item, **descriptor, "parts": chunks})
    # Keep the bytes identical when replaying a source read from a sorted JSON receipt.
    manifest = encode({"schema": SCHEMA, "source": json.loads(source_identity), "filter": mask, "variants": variants})
    require(describe(manifest)["bytes"] <= 64 * 1024, "shared reference manifest exceeds its byte limit")
    return manifest, parts


def _stage_reference(database, source, read_official_ready, mask, manifest, parts):
    identity = reference_identity(source, mask)
    signature = describe(manifest)["sha256"]
    marker = encode({"digest": signature})
    require(read_official_ready() == source, "owner generation changed before reference stage")
    found = database.query(_MANIFEST, (identity,))
    if not found:
        database.query(_INSERT_MANIFEST, (identity, signature, manifest))
        found = database.query(_MANIFEST, (identity,))
    require(found == [{"digest": signature, "json": manifest}], "shared reference manifest readback differs")
    select = "SELECT idx,json FROM private_projection_part WHERE identity=? AND kind='analytics'"
    current = database.query(select + " AND idx=?", (identity, READY_INDEX))
    require(current in ([], [{"idx": READY_INDEX, "json": marker}]), "reference ready marker differs")
    if not current:
        existing = {row["idx"] for row in database.query(
            "SELECT idx FROM private_projection_part WHERE identity=? AND kind='analytics'", (identity,))}
        require(existing.issubset(range(len(parts))), "unrecognized reference part exists")
        additions = [(_INSERT_PART, (identity, "analytics", index, part))
                     for index, part in enumerate(parts) if index not in existing]
        for batch in _write_batches(additions):
            database.batch(batch)
    total = database.query(
        "SELECT COUNT(*) AS total FROM private_projection_part WHERE identity=? AND kind='analytics' AND idx<>?",
        (identity, READY_INDEX),
    )
    require(total == [{"total": len(parts)}], "shared reference part inventory differs")
    for group in _batches(list(enumerate(parts))):
        expected = [{"idx": index, "json": part} for index, part in group]
        rows = database.query(select + " AND idx BETWEEN ? AND ? ORDER BY idx",
                              (identity, group[0][0], group[-1][0]))
        require(rows == expected, "shared reference part readback differs")
    require(read_official_ready() == source, "owner generation changed before reference selection")
    if not current:
        database.query(_INSERT_PART, (identity, "analytics", READY_INDEX, marker))
    require(database.query(select + " AND idx=?", (identity, READY_INDEX))
            == [{"idx": READY_INDEX, "json": marker}] and read_official_ready() == source,
            "reference view activation was not confirmed")
    return {"source": source, "manifest_sha256": signature, "parts": len(parts)}


def import_member_references(database, views, source, read_official_ready):
    """Validate the whole generation before staging anything. Select the default last."""
    require(isinstance(views, dict) and set(views) == set(EVENT_FILTERS)
            and all(type(key) is int for key in views), "incomplete reference event filters")
    checked = {}
    for mask in EVENT_FILTERS:
        checked[mask] = validated_display(views[mask], source)
        require(views[mask]["filter"] == mask, "reference event filter differs")
    return {mask: _stage_reference(database, source, read_official_ready, mask, *checked[mask])
            for mask in (1, 2, 3, 0)}


def build_member_reference(repo, node, bundle, ready_proof, directory, *, event_calendar, event_filter):
    require(type(event_filter) is int and event_filter in EVENT_FILTERS, "invalid reference event filter")
    builder = repo / "weak-early-beta-gate/scripts/prepare-new-a-reference-view.cjs"
    completed = subprocess.run(
        [node, str(builder), "--bundle", str(bundle), "--ready-proof", str(ready_proof),
         "--ready-proof-sha256", file_sha(ready_proof), "--event-calendar", str(event_calendar),
         "--event-filter", str(event_filter), "--out", str(directory)],
        cwd=repo, capture_output=True, timeout=240,
    )
    require(completed.returncode == 0, "owner reference projection build failed")
    result = directory / "reference-view.json"
    require(result.resolve(strict=True) == result and result.stat().st_size < 16 * 1024 * 1024,
            "owner reference projection exceeds its file limit")
    value = read(result)
    require(isinstance(value, dict) and type(value.get("filter")) is int and value["filter"] == event_filter,
            "reference event filter differs")
    return value


def build_member_references(repo, node, bundle, ready_proof, directory, event_calendar):
    """Render all filters from a single retained calendar and one verified owner observation."""
    from .dividend_ledger import prepare_payments

    event_calendar = Path(event_calendar)
    require(event_calendar.resolve(strict=True) == event_calendar and event_calendar.is_file(),
            "invalid reference event calendar")
    inputs = (event_calendar, ready_proof, bundle / "manifest.json")
    pins = tuple(file_sha(path) for path in inputs)
    prepare_payments(repo, bundle)
    directory.mkdir(exist_ok=True)
    views = {}
    for mask in EVENT_FILTERS:
        require(tuple(file_sha(path) for path in inputs) == pins, "reference inputs changed before build")
        views[mask] = build_member_reference(
            repo, node, bundle, ready_proof, directory / str(mask),
            event_calendar=event_calendar, event_filter=mask,
        )
        require(tuple(file_sha(path) for path in inputs) == pins, "reference inputs changed during build")
    return views
