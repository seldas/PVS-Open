"""openFDA FAERS (drug/event) and SPL Labeling (drug/label) HTTP client with caching and query builders."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from pvs_open import __version__
from pvs_open.storage import StudyStore

OPENFDA_EVENT_URL = "https://api.fda.gov/drug/event.json"
OPENFDA_LABEL_URL = "https://api.fda.gov/drug/label.json"


class OpenFDAError(RuntimeError):
    """Structured error raised when openFDA rejects a request or is unreachable."""

    def __init__(self, message: str, status_code: int | None = None, code: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _extract_openfda_error(resp: httpx.Response) -> tuple[str | None, str | None]:
    try:
        body = resp.json()
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            return (
                str(err.get("code")) if err.get("code") else None,
                str(err.get("message")) if err.get("message") else None,
            )
    except Exception:
        pass
    return (None, None)

PUBLIC_DATA_NOTICE = (
    "Informational public data only — not medical advice. Public openFDA FAERS reports are "
    "spontaneous, exclude clinical narratives, cannot establish drug-event causation, and do not "
    "measure true incidence rates."
)

# OpenFDA E2B R2 code maps
SEX_MAP = {"0": "Unknown", "1": "Male", "2": "Female"}
AGE_GROUP_MAP = {
    "1": "Neonate",
    "2": "Infant",
    "3": "Child",
    "4": "Adolescent",
    "5": "Adult",
    "6": "Elderly",
}
DRUG_ROLE_MAP = {
    "1": "Suspect",
    "2": "Concomitant",
    "3": "Interacting",
}
ACTION_DRUG_MAP = {
    "1": "Drug withdrawn",
    "2": "Dose reduced",
    "3": "Dose increased",
    "4": "Dose not changed",
    "5": "Unknown",
    "6": "Not applicable",
}
RECHALLENGE_MAP = {
    "1": "Positive rechallenge (recurred)",
    "2": "Negative rechallenge (did not recur)",
    "3": "Unknown / Not applicable",
}
OUTCOME_MAP = {
    "1": "Recovered/resolved",
    "2": "Recovering/resolving",
    "3": "Not recovered/not resolved",
    "4": "Recovered/resolved with sequelae",
    "5": "Fatal",
    "6": "Unknown",
}
QUALIFICATION_MAP = {
    "1": "Physician",
    "2": "Pharmacist",
    "3": "Other Health Professional",
    "4": "Lawyer",
    "5": "Consumer / Non-HP",
}


def sanitize_term(term: str) -> str:
    """Remove characters that break openFDA quoted search clauses."""
    return re.sub(r'["\\]', "", term).strip()


def normalize_date_bound(date_str: str | None, is_end: bool = False) -> str | None:
    """Normalize YYYY, YYYY-MM, or YYYY-MM-DD into openFDA YYYYMMDD format."""
    if not date_str:
        return None
    digits = re.sub(r"[^0-9]", "", date_str.strip())
    if len(digits) == 4:
        return f"{digits}1231" if is_end else f"{digits}0101"
    if len(digits) == 6:
        return f"{digits}31" if is_end else f"{digits}01"
    if len(digits) >= 8:
        return digits[:8]
    return None


@dataclass
class QueryFilter:
    """Structured filters applied consistently across openFDA search and 2x2 counts."""

    date_from: str | None = None
    date_to: str | None = None
    serious_only: bool = False
    suspect_only: bool = False
    sex: str | None = None  # "1" (Male) or "2" (Female) or "male"/"female"
    age_group: str | None = None  # "1".."6"
    country: str | None = None  # ISO-2 country code e.g. "US"
    reporter_qualification: str | None = None  # "1".."5"

    def to_dict(self) -> dict[str, Any]:
        return {
            "date_from": self.date_from,
            "date_to": self.date_to,
            "serious_only": self.serious_only,
            "suspect_only": self.suspect_only,
            "sex": self.sex,
            "age_group": self.age_group,
            "country": self.country,
            "reporter_qualification": self.reporter_qualification,
        }


def build_drug_clause(drug: str, suspect_only: bool = False) -> str:
    """Build an openFDA search clause matching a drug across generic, substance, brand, and medicinalproduct."""
    clean = sanitize_term(drug).upper()
    encoded = quote(clean, safe=" -/")
    name_clause = (
        f'(patient.drug.openfda.generic_name.exact:"{encoded}"'
        f'+patient.drug.openfda.substance_name.exact:"{encoded}"'
        f'+patient.drug.openfda.brand_name.exact:"{encoded}"'
        f'+patient.drug.medicinalproduct:"{encoded}")'
    )
    if suspect_only:
        return f"({name_clause}+AND+patient.drug.drugcharacterization:1)"
    return name_clause


def build_event_clause(event_pt: str) -> str:
    """Build an openFDA search clause matching an exact MedDRA Preferred Term."""
    clean = sanitize_term(event_pt)
    encoded = quote(clean, safe=" -/(),")
    return f'patient.reaction.reactionmeddrapt.exact:"{encoded}"'


def build_filter_clauses(qf: QueryFilter | None) -> list[str]:
    """Build openFDA search clauses for date range, seriousness, demographics, and geography."""
    if qf is None:
        return []
    clauses: list[str] = []

    d_from = normalize_date_bound(qf.date_from, is_end=False)
    d_to = normalize_date_bound(qf.date_to, is_end=True)
    if d_from or d_to:
        lo = d_from or "20040101"
        hi = d_to or "20991231"
        clauses.append(f"receivedate:[{lo}+TO+{hi}]")

    if qf.serious_only:
        clauses.append("serious:1")

    if qf.sex:
        sx = qf.sex.strip().lower()
        if sx in {"1", "m", "male"}:
            clauses.append("patient.patientsex:1")
        elif sx in {"2", "f", "female"}:
            clauses.append("patient.patientsex:2")

    if qf.age_group:
        ag = qf.age_group.strip()
        if ag in AGE_GROUP_MAP:
            clauses.append(f"patient.patientagegroup:{ag}")

    if qf.country:
        cc = sanitize_term(qf.country).upper()
        if cc:
            clauses.append(f'occurcountry:"{quote(cc, safe="")}"')

    if qf.reporter_qualification:
        rq = qf.reporter_qualification.strip()
        if rq in QUALIFICATION_MAP:
            clauses.append(f"primarysource.qualification:{rq}")

    return clauses


def combine_clauses(clauses: list[str]) -> str:
    """Join non-empty search clauses with openFDA +AND+ operator."""
    valid = [c for c in clauses if c]
    return "+AND+".join(valid)


class OpenFDAClient:
    """Resilient openFDA HTTP client with SQLite response caching and retry backoff."""

    def __init__(
        self,
        store: StudyStore | None = None,
        api_key: str | None = None,
        timeout: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.store = store
        self.api_key = api_key
        self.timeout = timeout
        self._external_client = http_client

    def _build_url(
        self,
        base_url: str,
        search: str | None = None,
        count: str | None = None,
        limit: int | None = None,
        skip: int | None = None,
        include_key: bool = True,
    ) -> str:
        params: list[str] = []
        if include_key and self.api_key:
            params.append(f"api_key={quote(self.api_key, safe='')}")
        if search:
            params.append(f"search={search}")
        if count:
            params.append(f"count={count}")
        if limit is not None:
            params.append(f"limit={limit}")
        if skip is not None and skip > 0:
            params.append(f"skip={skip}")
        if not params:
            return base_url
        return f"{base_url}?{'&'.join(params)}"

    def _request_json(
        self,
        base_url: str,
        search: str | None = None,
        count: str | None = None,
        limit: int | None = None,
        skip: int | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        cache_sig = self._build_url(
            base_url, search=search, count=count, limit=limit, skip=skip, include_key=False
        )
        if use_cache and self.store is not None:
            cached = self.store.get_cached(base_url, cache_sig)
            if cached is not None:
                return cached

        url = self._build_url(
            base_url, search=search, count=count, limit=limit, skip=skip, include_key=True
        )
        headers = {"User-Agent": f"PVS-Open/{__version__} (AI-Native Pharmacovigilance Surveillance)"}

        client = self._external_client or httpx.Client(timeout=self.timeout)
        close_after = self._external_client is None
        try:
            last_error: Exception | None = None
            last_status: int | None = None
            for attempt in range(5):
                try:
                    resp = client.get(url, headers=headers)
                    if resp.status_code == 404:
                        empty_payload: dict[str, Any] = {
                            "meta": {"results": {"total": 0}},
                            "results": [],
                        }
                        if use_cache and self.store is not None:
                            self.store.set_cached(base_url, cache_sig, empty_payload)
                        return empty_payload
                    if resp.status_code in (401, 403):
                        err_code, err_msg = _extract_openfda_error(resp)
                        detail = f" ({err_msg})" if err_msg else ""
                        raise OpenFDAError(
                            f"openFDA rejected your API key (HTTP {resp.status_code}){detail}. "
                            "Check or clear your API key in Settings & Library.",
                            status_code=resp.status_code,
                            code=err_code or "API_KEY_INVALID",
                        )
                    if resp.status_code == 429:
                        last_status = 429
                        retry_after = resp.headers.get("Retry-After")
                        wait_s: float
                        try:
                            wait_s = max(1.0, min(float(retry_after), 60.0)) if retry_after else float(2 ** (attempt + 1))
                        except ValueError:
                            wait_s = float(2 ** (attempt + 1))
                        time.sleep(wait_s)
                        continue
                    if 400 <= resp.status_code < 500:
                        err_code, err_msg = _extract_openfda_error(resp)
                        detail = err_msg or f"HTTP {resp.status_code}"
                        raise OpenFDAError(
                            f"openFDA could not process this query: {detail}",
                            status_code=resp.status_code,
                            code=err_code or "BAD_REQUEST",
                        )
                    if resp.status_code >= 500:
                        last_status = resp.status_code
                        time.sleep(0.8 * (attempt + 1))
                        continue
                    resp.raise_for_status()
                    data = resp.json()
                    if use_cache and self.store is not None:
                        self.store.set_cached(base_url, cache_sig, data)
                    return data
                except OpenFDAError:
                    raise
                except httpx.HTTPError as exc:
                    last_error = exc
                    time.sleep(0.6 * (attempt + 1))
            if last_status == 429:
                raise OpenFDAError(
                    "openFDA rate limit reached after retries. Wait a minute or add a free openFDA API key in Settings & Library.",
                    status_code=429,
                    code="RATE_LIMITED",
                )
            if last_status and last_status >= 500:
                raise OpenFDAError(
                    f"openFDA service is temporarily unavailable (HTTP {last_status}). Please try again shortly.",
                    status_code=last_status,
                    code="UPSTREAM_ERROR",
                )
            raise OpenFDAError(
                f"Could not reach api.fda.gov after retries: {last_error}",
                status_code=None,
                code="NETWORK_ERROR",
            )
        finally:
            if close_after:
                client.close()

    def verify_api_key(self, api_key: str) -> dict[str, Any]:
        """Verify an openFDA API key with a single fast request (no retries)."""
        cleaned = api_key.strip()
        if not cleaned:
            return {"valid": False, "status_code": 400, "message": "API key cannot be empty."}

        url = f"{OPENFDA_EVENT_URL}?api_key={quote(cleaned, safe='')}&limit=1"
        headers = {"User-Agent": f"PVS-Open/{__version__} (AI-Native Pharmacovigilance Surveillance)"}
        client = self._external_client or httpx.Client(timeout=8.0)
        close_after = self._external_client is None
        try:
            resp = client.get(url, headers=headers)
            if resp.status_code in (200, 404):
                return {"valid": True, "status_code": resp.status_code, "message": "API key verified with api.fda.gov."}
            if resp.status_code in (401, 403):
                _, err_msg = _extract_openfda_error(resp)
                detail = f" ({err_msg})" if err_msg else ""
                return {
                    "valid": False,
                    "status_code": resp.status_code,
                    "message": f"Invalid openFDA API key — rejected by api.fda.gov{detail}.",
                }
            if resp.status_code == 429:
                return {
                    "valid": None,
                    "status_code": 429,
                    "message": "openFDA rate limit reached right now; key saved without live verification.",
                }
            return {
                "valid": None,
                "status_code": resp.status_code,
                "message": f"openFDA returned HTTP {resp.status_code}; key saved without live verification.",
            }
        except httpx.HTTPError:
            return {
                "valid": None,
                "status_code": None,
                "message": "Could not reach api.fda.gov (offline or timed out); key saved without live verification.",
            }
        finally:
            if close_after:
                client.close()

    def count_total(self, search: str | None = None, use_cache: bool = True) -> int:
        """Return total matching FAERS report count for a search expression."""
        data = self._request_json(OPENFDA_EVENT_URL, search=search, limit=1, use_cache=use_cache)
        return int(data.get("meta", {}).get("results", {}).get("total", 0))

    def count_field(
        self,
        count_field: str,
        search: str | None = None,
        limit: int | None = 25,
    ) -> list[dict[str, Any]]:
        """Execute an openFDA count= aggregation and return [{term, count}, ...]."""
        effective_limit = None if (limit is None or count_field == "receivedate") else min(max(1, limit), 1000)
        data = self._request_json(
            OPENFDA_EVENT_URL,
            search=search,
            count=count_field,
            limit=effective_limit,
        )
        results = data.get("results", [])
        return [
            {
                "term": item.get("term", item.get("time", "")),
                "count": int(item.get("count", 0)),
            }
            for item in results
        ]

    def fetch_events(
        self,
        search: str,
        max_records: int = 100,
    ) -> dict[str, Any]:
        """Fetch structured FAERS case records (paginating in chunks of 100 up to max_records)."""
        capped = min(max(1, max_records), 1000)
        all_results: list[dict[str, Any]] = []
        total = 0
        skip = 0

        while len(all_results) < capped:
            batch_limit = min(100, capped - len(all_results))
            data = self._request_json(
                OPENFDA_EVENT_URL,
                search=search,
                limit=batch_limit,
                skip=skip,
            )
            total = int(data.get("meta", {}).get("results", {}).get("total", 0))
            batch = data.get("results", [])
            if not batch:
                break
            all_results.extend(batch)
            skip += len(batch)
            if len(all_results) >= total or len(batch) < batch_limit:
                break

        return {
            "total": total,
            "fetched": len(all_results),
            "results": all_results,
            "query": search,
        }

    def iter_all_events(
        self,
        search: str | None,
        date_from: str | None = None,
        date_to: str | None = None,
        page_size: int = 1000,
        max_records: int | None = None,
        pace_without_key: bool = True,
    ) -> Iterator[dict[str, Any]]:
        """
        Stream matching FAERS event records cleanly.
        - Uses openFDA's maximum page size (limit=1000) for 10x faster pagination.
        - Automatically applies binary `receivedate` sharding whenever a query exceeds
          openFDA's 25,000-record `skip` window (with +2 day UTC safety margin).
        - Applies smooth request pacing (~1.55s/page) when no API key is set on multi-page
          streams so downloads stay safely under openFDA's 40 req/min limit without 429 truncation.
        - Optional `max_records` cap (used in Cloud Demo Mode; None = 100% unlimited locally).
        """
        max_skip_window = 25000
        eff_page = min(max(1, page_size), 1000)
        yielded_total = 0
        pages_fetched = 0

        def _parse_yyyymmdd(s: str | None, fallback: date) -> date:
            if not s:
                return fallback
            try:
                return datetime.strptime(s[:8], "%Y%m%d").date()
            except ValueError:
                return fallback

        def _strip_receivedate(expr: str) -> str:
            cleaned = re.sub(r"(?:^|\+AND\+)receivedate:\[[^\]]+\]", "", expr)
            cleaned = re.sub(r"^\+AND\+", "", cleaned).strip()
            return cleaned

        def _stream_window(expr: str, total_hint: int) -> Iterator[dict[str, Any]]:
            nonlocal yielded_total, pages_fetched
            skip = 0
            fetched = 0
            cap = min(total_hint, max_skip_window)
            while fetched < cap and skip <= max_skip_window:
                if max_records is not None and yielded_total >= max_records:
                    return
                remaining_global = (max_records - yielded_total) if max_records is not None else cap
                batch_limit = min(eff_page, cap - fetched, remaining_global)
                if batch_limit <= 0:
                    return
                if pace_without_key and not self.api_key and pages_fetched > 0:
                    time.sleep(1.55)
                data = self._request_json(
                    OPENFDA_EVENT_URL,
                    search=expr or None,
                    limit=batch_limit,
                    skip=skip,
                    use_cache=False,
                )
                pages_fetched += 1
                batch = data.get("results", [])
                if not batch:
                    break
                for rec in batch:
                    yield rec
                    yielded_total += 1
                    if max_records is not None and yielded_total >= max_records:
                        return
                fetched += len(batch)
                skip += len(batch)
                if len(batch) < batch_limit:
                    break

        def _stream_sharded(base_expr: str, lo: date, hi: date) -> Iterator[dict[str, Any]]:
            if max_records is not None and yielded_total >= max_records:
                return
            shard_clause = f"receivedate:[{lo.strftime('%Y%m%d')}+TO+{hi.strftime('%Y%m%d')}]"
            shard_expr = combine_clauses([base_expr, shard_clause])
            shard_total = self.count_total(shard_expr, use_cache=False)
            if shard_total <= 0:
                return
            if shard_total <= max_skip_window or lo >= hi:
                yield from _stream_window(shard_expr, shard_total)
                return
            span_days = (hi - lo).days
            mid = lo + timedelta(days=span_days // 2)
            yield from _stream_sharded(base_expr, lo, mid)
            yield from _stream_sharded(base_expr, mid + timedelta(days=1), hi)

        expr = search or ""
        total = self.count_total(expr or None, use_cache=False)
        if total <= 0:
            return
        if total <= max_skip_window or (max_records is not None and max_records <= max_skip_window):
            yield from _stream_window(expr, total)
            return

        lo_str = normalize_date_bound(date_from, is_end=False)
        hi_str = normalize_date_bound(date_to, is_end=True)
        lo_date = _parse_yyyymmdd(lo_str, date(2004, 1, 1))
        hi_date = _parse_yyyymmdd(hi_str, date.today() + timedelta(days=2))
        if hi_date < lo_date:
            lo_date, hi_date = hi_date, lo_date
        base_expr = _strip_receivedate(expr)
        yield from _stream_sharded(base_expr, lo_date, hi_date)

    def fetch_drug_labels(self, drug: str, limit: int = 5) -> list[dict[str, Any]]:
        """Fetch SPL drug label records from openFDA drug/label endpoint."""
        clean = sanitize_term(drug).upper()
        encoded = quote(clean, safe=" -/")
        search = (
            f'openfda.generic_name.exact:"{encoded}"'
            f'+openfda.substance_name.exact:"{encoded}"'
            f'+openfda.brand_name.exact:"{encoded}"'
        )
        data = self._request_json(
            OPENFDA_LABEL_URL,
            search=search,
            limit=min(max(1, limit), 10),
        )
        return data.get("results", [])
