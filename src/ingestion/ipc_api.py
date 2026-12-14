"""IPC-CH API ingestion (Handoff Section 6 / Table 10; Table 18 Order 6).

Governed by Handoff Table 3 (verified OpenAPI spec) and Table 10 (the eleven
pipeline steps). A live authenticated pull (13 Dec 2026) showed the real
/areas/{id}/{period} response differs substantially from what the Handoff's
prose documents -- every difference below is a verified, observed fact, not
an assumption:

- No "id" property on an area feature; the area identifier is "aar_id".
- No "from"/"to" validity-date fields at all (checked across 26 areas, two
  periods). from_date/to_date are therefore always NULL on every row this
  module writes; calendar-month expansion from an IPC analysis onto specific
  months is explicitly a later step's job (src/features/build_labels.py,
  Table 18 Order 9), not this one.
- No "country"/"year"/"condition" on the area feature; "year" is taken from
  the parent analysis object instead (period/condition are implicitly KE/A
  since that is all this client ever queries).
- "period" is called "ipc_period" on the feature.
- No "risk_of_famine" field at all (checked across 26 areas, two periods).
  ipc_observation.risk_of_famine is therefore always NULL.
- Population is NOT a phases[] array; it is flat phase1_population ..
  phase5_population (+ phase1_percent .. phase5_percent, + colours).
- "population_phase_worse" / "population_percentage_phase_worse" exist but
  were observed NULL on every area in a live pull, including areas with a
  clearly nonzero Phase 4 population (Turkana: phase4_population=107400,
  population_phase_worse=None). A different pair, "population_min" /
  "population_percentage_min", arithmetically equals the Phase-3-or-worse
  population and percentage exactly (verified: Turkana phase3+phase4+phase5
  = 268500+107400+0 = 375900 = population_min; percentage 0.25+0.1+0 = 0.35
  = population_percentage_min). ipc_observation.phase3_worse_population /
  phase3_worse_percentage are therefore populated from population_min /
  population_percentage_min, not from the nulled population_phase_worse
  pair, and this mapping is a verified inference from live arithmetic, not
  a guess from the field's name alone.
- geometry can be Point as well as Polygon/MultiPolygon.
- Kenya's area list includes refugee-camp sub-areas (Dadaab inside Garissa;
  Kakuma, Kalobeyei inside Turkana) alongside the host county itself; see
  src/geospatial/mapping.py's docstring for how this is handled (flagged as
  a conflict for human review, never silently merged).
- "overall_phase" can legitimately be 0, not just 1-5. Confirmed live (13 Dec
  2026) on analysis 33434319 ("Kenya - Acute Food Insecurity January 2023
  (SRA)"), area "Elgeyo-Marakwet" (aar_id 33434380): estimated_population is
  known (495239) but every phase*_population is 0, population_min is "0",
  justification is empty, and critically color is "#ddd" -- grey, distinct
  from the phase 1-5 colour ramp ("#CCFFCC".."#640000") used on every other
  area. This is IPC's own marker for "not yet classified in this analysis",
  not a data error. validate_response() therefore accepts overall_phase in
  0..5 (previously only 1..5) and skips the phase-population-sum sanity
  check specifically when overall_phase == 0 (a zero-everywhere phase
  breakdown is expected there, not a mismatch to catch). ipc_observation's
  own schema constrains overall_phase to CHECK (BETWEEN 1 AND 5), so
  clean_and_transform() maps a 0 to NULL when building the row -- NULL
  correctly represents "not classified" and passes that CHECK trivially;
  this is a mapping decision in this module, not a schema change.

What IPC data may and may not be used for (Handoff Section 6): allowed --
the food-security component of the DRI, the food-security page, operational
label evaluation, population figures. Not allowed -- presenting IPC phases
as meteorological drought measurements, altering classifications or
colours, redistributing raw API payloads beyond the Terms of Use, or
embedding the key anywhere client-side.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from shapely.geometry import shape as shapely_shape

from config.environment import IPC_API_KEY as _ENV_IPC_API_KEY
from config.logging_config import get_logger
from config.settings import EXTERNAL_DATA_DIR, IPC_BASE_URL, IPC_CACHE_TTL_DAYS, IPC_COUNTRY, IPC_TYPE
from src import db
from src.geospatial import mapping
from src.ingestion import utils

logger = get_logger(__name__)

IPC_CACHE_DIR = EXTERNAL_DATA_DIR / "ipc"
PERIODS = ("C", "P")  # Handoff Table 10 step 2: "each available period (C then P)"

# Status codes after which utils.fetch() has already retried/backed off and
# given up; Table 10 step 10 treats these as "keep running on cached data".
_FALLBACK_STATUSES = {401, 403, 429, 500, 502, 503, 504}


class IpcAuthError(RuntimeError):
    """401/403: a key problem. Caller should fall back to cache if any exists."""


class IpcTerminalFetchError(RuntimeError):
    """429-exhausted or 5xx-exhausted (or a raw connection failure). Caller
    should fall back to cache if any exists."""


class IpcClient:
    """Handoff Table 10 step 1: key via env, query-param auth, 30s timeout,
    HTTPS only, key never logged (config.logging_config.KeyRedactFilter
    already redacts it from every log line; this client additionally never
    builds a log message containing the raw key itself).
    """

    def __init__(self, key: str | None = None, session: requests.Session | None = None):
        self.key = key if key is not None else _ENV_IPC_API_KEY
        self.session = session or utils.get_session()

    def health(self) -> dict[str, Any]:
        """GET /health -- unauthenticated connectivity probe."""
        resp = self.session.get(f"{IPC_BASE_URL}/health", timeout=utils.DEFAULT_TIMEOUT)
        resp.raise_for_status()
        return resp.json() if resp.content else {}

    def _get(self, path: str, params: dict[str, Any]) -> requests.Response:
        if not self.key:
            raise ValueError("IPC_API_KEY is not set -- cannot call the authenticated IPC API")
        params = dict(params)
        params["key"] = self.key
        url = f"{IPC_BASE_URL}{path}"
        try:
            return utils.fetch(url, session=self.session, params=params)
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 400:
                raise ValueError(f"IPC API rejected the request (400) for {path}: {exc}") from exc
            if status in (401, 403):
                raise IpcAuthError(f"IPC API authentication failed ({status}) for {path}") from exc
            if status in _FALLBACK_STATUSES:
                raise IpcTerminalFetchError(f"IPC API call to {path} failed terminally ({status})") from exc
            raise
        except requests.exceptions.RequestException as exc:
            raise IpcTerminalFetchError(f"IPC API call to {path} failed: {exc}") from exc

    def list_analyses(self, country: str = IPC_COUNTRY, type_: str = IPC_TYPE) -> list[dict[str, Any]]:
        resp = self._get("/analyses", {"country": country, "type": type_, "format": "json"})
        data = resp.json()
        return data if isinstance(data, list) else []

    def fetch_areas(self, analysis_id: str, period: str) -> dict[str, Any] | None:
        """GET /areas/{id}/{period}. Returns None (not an error) on a 404 --
        not every analysis has every period (older analyses may lack P)."""
        if not self.key:
            raise ValueError("IPC_API_KEY is not set -- cannot call the authenticated IPC API")
        params = {"format": "geojson", "key": self.key}
        url = f"{IPC_BASE_URL}/areas/{analysis_id}/{period}"
        try:
            resp = utils.fetch(url, session=self.session, params=params)
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 404:
                return None
            if status == 400:
                raise ValueError(f"IPC API rejected areas/{analysis_id}/{period} (400): {exc}") from exc
            if status in (401, 403):
                raise IpcAuthError(f"IPC API authentication failed ({status}) for areas/{analysis_id}/{period}") from exc
            if status in _FALLBACK_STATUSES:
                raise IpcTerminalFetchError(f"areas/{analysis_id}/{period} failed terminally ({status})") from exc
            raise
        except requests.exceptions.RequestException as exc:
            raise IpcTerminalFetchError(f"areas/{analysis_id}/{period} failed: {exc}") from exc
        return resp.json()


def validate_response(feature_collection: dict[str, Any], context: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Handoff Table 10 step 3, against the verified live schema (see module
    docstring). Returns (valid_features, quarantined), each quarantined entry
    is {"feature": ..., "reasons": [...]}. Raises if more than 5% of the
    features in this one response are quarantined (never silently drops
    more than that without failing loudly).
    """
    if feature_collection.get("type") != "FeatureCollection":
        raise ValueError(f"{context}: expected a FeatureCollection, got {feature_collection.get('type')!r}")

    features = feature_collection.get("features", [])
    valid: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []

    for feature in features:
        reasons: list[str] = []
        props = feature.get("properties") or {}

        overall_phase = props.get("overall_phase")
        if not isinstance(overall_phase, int) or not (0 <= overall_phase <= 5):
            reasons.append(f"overall_phase invalid: {overall_phase!r}")

        if not props.get("aar_id"):
            reasons.append("aar_id missing")
        if not props.get("anl_id"):
            reasons.append("anl_id missing")
        if not props.get("title"):
            reasons.append("title missing")

        period = props.get("ipc_period")
        if period not in ("C", "P", "A"):
            reasons.append(f"ipc_period invalid: {period!r}")

        phase_pops: dict[int, float] = {}
        for n in range(1, 6):
            value = props.get(f"phase{n}_population")
            if value is None or value < 0:
                reasons.append(f"phase{n}_population invalid: {value!r}")
            else:
                phase_pops[n] = value

        est_pop_raw = props.get("estimated_population")
        try:
            est_pop = int(str(est_pop_raw).replace(",", ""))
            if est_pop < 0:
                reasons.append("estimated_population negative")
        except (TypeError, ValueError):
            est_pop = None
            reasons.append(f"estimated_population not parseable: {est_pop_raw!r}")

        if est_pop is not None and len(phase_pops) == 5 and overall_phase != 0:
            phase_sum = sum(phase_pops.values())
            if abs(phase_sum - est_pop) > max(1, est_pop * 0.01):
                reasons.append(f"phase populations sum to {phase_sum}, estimated_population is {est_pop}")

        geom = feature.get("geometry") or {}
        if geom.get("type") not in ("Polygon", "MultiPolygon", "Point"):
            reasons.append(f"geometry type invalid: {geom.get('type')!r}")

        if reasons:
            quarantined.append({"feature": feature, "reasons": reasons})
        else:
            valid.append(feature)

    total = len(features)
    if total > 0 and len(quarantined) / total > 0.05:
        raise ValueError(
            f"{context}: {len(quarantined)}/{total} features quarantined (over 5%): "
            f"{[q['reasons'] for q in quarantined[:5]]}"
        )
    return valid, quarantined


def _scaled_percentage(value: Any) -> float | None:
    if value is None:
        return None
    try:
        pct = float(value)
    except (TypeError, ValueError):
        return None
    if pct > 1:
        pct = pct / 100.0
    return pct


def clean_and_transform(
    valid_features: list[dict[str, Any]],
    analysis: dict[str, Any],
    county_lookup: dict[str, str],
    fetched_at: str,
    source_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Dedupe on (area_id, analysis_id, period); flatten phase populations;
    map area -> county via county_lookup (built by src.geospatial.mapping);
    build ipc_observation rows. Returns (rows, areas_for_mapping) where
    areas_for_mapping is the shape src.geospatial.mapping.match_areas()
    expects, for any feature not yet in county_lookup.
    """
    seen: set[tuple[str, str, str]] = set()
    rows: list[dict[str, Any]] = []
    areas_for_mapping: list[dict[str, Any]] = []

    for feature in valid_features:
        props = feature["properties"]
        area_id = str(props["aar_id"])
        analysis_id = str(props["anl_id"])
        period = props["ipc_period"]

        key = (area_id, analysis_id, period)
        if key in seen:
            continue
        seen.add(key)

        title = props["title"]
        county_id = county_lookup.get(area_id)
        if county_id is None:
            geom = feature.get("geometry")
            areas_for_mapping.append({
                "ipc_area_title": title, "ipc_area_id": area_id,
                "anl_id": analysis_id,
                "geometry": shapely_shape(geom) if geom else None,
            })
            continue

        est_pop = int(str(props["estimated_population"]).replace(",", ""))
        row = {
            "ipc_obs_id": str(uuid.uuid4()),
            "county_id": county_id,
            "analysis_id": analysis_id,
            "area_id": area_id,
            "year": analysis.get("year"),
            "period": period,
            "from_date": None,
            "to_date": None,
            # 0 means "not yet classified in this analysis" (see module docstring);
            # ipc_observation.overall_phase is CHECK (BETWEEN 1 AND 5), so 0 -> NULL.
            "overall_phase": props["overall_phase"] if props["overall_phase"] else None,
            "estimated_population": est_pop,
            "phase_1_population": props["phase1_population"],
            "phase_2_population": props["phase2_population"],
            "phase_3_population": props["phase3_population"],
            "phase_4_population": props["phase4_population"],
            "phase_5_population": props["phase5_population"],
            "phase3_worse_population": (
                int(str(props["population_min"]).replace(",", ""))
                if props.get("population_min") not in (None, "") else None
            ),
            "phase3_worse_percentage": _scaled_percentage(props.get("population_percentage_min")),
            "risk_of_famine": None,  # never present in the live API; see module docstring
            "fetched_at": fetched_at,
            "source_id": source_id,
        }
        rows.append(row)

    return rows, areas_for_mapping


def _cache_dirs() -> list[Path]:
    if not IPC_CACHE_DIR.exists():
        return []
    return sorted((p for p in IPC_CACHE_DIR.iterdir() if p.is_dir()), key=lambda p: p.name)


def _latest_cache_dir() -> Path | None:
    dirs = _cache_dirs()
    return dirs[-1] if dirs else None


def _cache_age_days(cache_dir: Path) -> float:
    manifest_path = cache_dir / "manifest.json"
    if not manifest_path.exists():
        return float("inf")
    manifest = json.loads(manifest_path.read_text())
    fetched_at = manifest.get("fetched_at")
    if not fetched_at:
        return float("inf")
    fetched_dt = datetime.strptime(fetched_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - fetched_dt).total_seconds() / 86400.0


def _write_cache(cache_dir: Path, analyses: list[dict[str, Any]], areas_by_key: dict[str, dict[str, Any]]) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "analyses.json").write_text(json.dumps(analyses, indent=2))
    for key, payload in areas_by_key.items():
        safe_name = key.replace("/", "_")
        (cache_dir / f"areas_{safe_name}.json").write_text(json.dumps(payload, indent=2))
    manifest = {
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endpoint": "analyses + areas",
        "parameters": {"country": IPC_COUNTRY, "type": IPC_TYPE, "periods": list(PERIODS)},
        "analysis_count": len(analyses),
        "area_pull_count": len(areas_by_key),
    }
    (cache_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


def _load_cache(cache_dir: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    analyses = json.loads((cache_dir / "analyses.json").read_text())
    areas_by_key: dict[str, dict[str, Any]] = {}
    for path in cache_dir.glob("areas_*.json"):
        key = path.stem[len("areas_"):]
        areas_by_key[key] = json.loads(path.read_text())
    return analyses, areas_by_key


def run(
    conn=None,
    key: str | None = None,
    cache_ttl_days: float | None = None,
    force_refresh: bool = False,
    mapping_path: Path | None = None,
) -> dict[str, Any]:
    """Handoff Table 10, steps 1-11. Cache-first: if the most recent cache
    directory is within cache_ttl_days, the network is skipped entirely
    (step 8). On a terminal fetch failure (auth problem, exhausted
    retries/backoff, or a raw connection failure) with no usable cache,
    raises; with a usable cache, falls back to it and reports
    fetch_error/cache_used/cache_age_days so the caller can show a
    freshness banner (step 10). mapping_path overrides
    config/admin_mapping.csv (tests pass an isolated path so repeated runs
    never read or write the real project file).
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)
    cache_ttl_days = IPC_CACHE_TTL_DAYS if cache_ttl_days is None else cache_ttl_days
    key = key if key is not None else _ENV_IPC_API_KEY

    latest_dir = _latest_cache_dir()
    latest_age = _cache_age_days(latest_dir) if latest_dir else float("inf")

    cache_used = False
    fetch_error: str | None = None
    analyses: list[dict[str, Any]] = []
    areas_by_key: dict[str, dict[str, Any]] = {}

    use_cache_only = (not force_refresh) and latest_dir is not None and latest_age <= cache_ttl_days

    if use_cache_only:
        analyses, areas_by_key = _load_cache(latest_dir)
        cache_used = True
    elif not key:
        if latest_dir is not None:
            analyses, areas_by_key = _load_cache(latest_dir)
            cache_used = True
            fetch_error = "IPC_API_KEY not set; served from cache"
        else:
            raise ValueError("IPC_API_KEY is not set and no cache is available -- cannot fetch IPC data")
    else:
        client = IpcClient(key=key)
        try:
            analyses = client.list_analyses()
            for analysis in analyses:
                analysis_id = str(analysis["id"])
                for period in PERIODS:
                    fc = client.fetch_areas(analysis_id, period)
                    if fc is not None:
                        areas_by_key[f"{analysis_id}_{period}"] = fc
            new_dir = IPC_CACHE_DIR / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            _write_cache(new_dir, analyses, areas_by_key)
            latest_dir = new_dir
            latest_age = 0.0
        except (IpcAuthError, IpcTerminalFetchError) as exc:
            if latest_dir is not None:
                analyses, areas_by_key = _load_cache(latest_dir)
                cache_used = True
                fetch_error = str(exc)
            else:
                raise

    analyses_by_id = {str(a["id"]): a for a in analyses}
    county_lookup: dict[str, str] = {}
    # mapping_path: None (the default) means mapping.match_areas() uses its own default (config/admin_mapping.csv)

    all_rows: list[dict[str, Any]] = []
    all_quarantined = 0
    all_unmatched: list[dict[str, Any]] = []
    all_conflicts: dict[str, Any] = {}
    fetched_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    for key_str, fc in areas_by_key.items():
        analysis_id, period = key_str.rsplit("_", 1)
        analysis = analyses_by_id.get(analysis_id, {})
        valid, quarantined = validate_response(fc, context=f"analysis {analysis_id} period {period}")
        all_quarantined += len(quarantined)

        # Resolve mapping for any area not yet known, then build rows.
        _, pending = clean_and_transform(valid, analysis, county_lookup, fetched_at, source_id="")
        if pending:
            match_result = mapping.match_areas(pending, mapping_path=mapping_path)
            county_lookup.update(match_result["mapping"])
            all_unmatched.extend(match_result["unmatched"])
            for cid, titles in match_result["conflicts"].items():
                all_conflicts.setdefault(cid, set()).update(titles)

        source_id = utils.log_provenance(
            dataset_name=f"ipc_ke_{analysis_id}_{period}",
            organisation="FAO IPC Global Support Unit",
            access_url=f"{IPC_BASE_URL}/areas/{analysis_id}/{period}",
            license="IPC API Terms of Use (March 2023) plus the access agreement",
            sha256=hashlib.sha256(json.dumps(fc, sort_keys=True).encode()).hexdigest(),
            row_count=len(valid),
            open_status="restricted",
            conn=conn,
        )
        rows, _ = clean_and_transform(valid, analysis, county_lookup, fetched_at, source_id)
        all_rows.extend(rows)

    written = db.upsert_rows("ipc_observation", all_rows, conn=conn) if all_rows else 0

    return {
        "analyses_fetched": len(analyses),
        "area_pulls": len(areas_by_key),
        "rows_written": written,
        "quarantined_total": all_quarantined,
        "unmatched_areas": len(all_unmatched),
        "conflicts": {cid: sorted(titles) for cid, titles in all_conflicts.items()},
        "cache_used": cache_used,
        "cache_age_days": None if latest_dir is None else round(latest_age, 2),
        "fetch_error": fetch_error,
    }