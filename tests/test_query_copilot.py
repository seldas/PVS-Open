"""Unit tests for v0.2.0 AI-Native Pre-flight Diagnostics, Term Resolution, and Custom Query Execution."""

from __future__ import annotations

import json
from typing import Any

from pvs_open.analytics import export_study_to_csv, export_study_to_json, export_study_to_markdown
from pvs_open.openfda_client import OpenFDAClient
from pvs_open.query_copilot import (
    CustomQuerySpec,
    preflight_query,
    resolve_terms,
    run_custom_query,
    stream_custom_query_csv,
    stream_custom_query_json,
)
from pvs_open.snapshot_html import export_study_to_snapshot_html


class _FakeOpenFDAClient:
    """Deterministic stub of OpenFDAClient for fast offline unit testing."""

    def count_total(self, search: str | None = None, use_cache: bool = True) -> int:
        s = search or ""
        if 'reactionmeddrapt.exact:"stomach%20pain"' in s or 'reactionmeddrapt.exact:"stomach pain"' in s:
            return 0
        if 'brand_name.exact:"OZEMPIC"' in s and "+AND+" not in s and "generic_name" not in s:
            return 45000
        if 'generic_name.exact:"OZEMPIC"' in s and "+AND+" not in s and "brand_name" not in s:
            return 0
        if 'substance_name.exact:"OZEMPIC"' in s and "+AND+" not in s and "brand_name" not in s:
            return 0
        if 'occurcountry:"JP"' in s:
            return 180
        if 'generic_name.exact:"SEMAGLUTIDE"' in s and "brand_name" not in s:
            return 69000
        if "OZEMPIC" in s or "SEMAGLUTIDE" in s:
            return 45000
        return 100000

    def count_field(self, count_field: str, search: str | None = None, limit: int | None = 25) -> list[dict[str, Any]]:
        s = search or ""
        if count_field == "patient.drug.openfda.generic_name.exact":
            return [{"term": "SEMAGLUTIDE", "count": 45000}]
        if count_field == "patient.drug.openfda.brand_name.exact":
            return [
                {"term": "OZEMPIC", "count": 45000},
                {"term": "WEGOVY", "count": 18000},
                {"term": "RYBELSUS", "count": 6000},
            ]
        if count_field == "patient.reaction.reactionmeddrapt.exact":
            if "abdominal" in s.lower() or "pain" in s.lower():
                return [
                    {"term": "ABDOMINAL PAIN UPPER", "count": 1420},
                    {"term": "ABDOMINAL PAIN", "count": 980},
                    {"term": "NAUSEA", "count": 3200},
                ]
            return [
                {"term": f"EVENT_{i}", "count": 500 - i * 20}
                for i in range(1, 12)
            ]
        if count_field == "primarysource.qualification":
            return [
                {"term": "5", "count": 130},  # Consumer (72% of 180)
                {"term": "1", "count": 35},
                {"term": "2", "count": 15},
            ]
        if count_field == "patient.drug.drugindication.exact":
            return [
                {"term": "TYPE 2 DIABETES MELLITUS", "count": 100},
                {"term": "WEIGHT CONTROL", "count": 60},
            ]
        if count_field == "occurcountry.exact":
            return [{"term": "US", "count": 120}, {"term": "JP", "count": 60}]
        return []

    def _all_sample_records(self) -> list[dict[str, Any]]:
        return [
            {
                "safetyreportid": f"1000{i}",
                "receivedate": f"2025010{i}",
                "occurcountry": "JP",
                "serious": "1",
                "seriousnesshospitalization": "1",
                "primarysource": {"qualification": "1"},
                "patient": {
                    "patientsex": "2",
                    "patientonsetage": 68,
                    "patientonsetageunit": "801",
                    "drug": [
                        {
                            "medicinalproduct": "OZEMPIC",
                            "drugcharacterization": "1",
                            "drugindication": "TYPE 2 DIABETES MELLITUS",
                        }
                    ],
                    "reaction": [{"reactionmeddrapt": "ABDOMINAL PAIN UPPER"}],
                },
            }
            for i in range(1, 9)
        ]

    def fetch_events(self, search: str, max_records: int = 100) -> dict[str, Any]:
        records = self._all_sample_records()[:max_records]
        return {"total": 180, "fetched": len(records), "results": records, "query": search}

    def iter_all_events(
        self,
        search: str | None,
        date_from: str | None = None,
        date_to: str | None = None,
        page_size: int = 1000,
        max_records: int | None = None,
        pace_without_key: bool = True,
    ):
        recs = self._all_sample_records()
        yield from (recs[:max_records] if max_records is not None else recs)


def test_preflight_catches_zero_hit_reaction_and_suggests_meddra_pts() -> None:
    client = _FakeOpenFDAClient()
    spec = CustomQuerySpec(drug="Ozempic", reactions=["stomach pain"], country="JP")
    res = preflight_query(client, spec)  # type: ignore[arg-type]

    assert res["status"] == "zero_hit_error"
    assert res["final_matching_reports"] == 0
    assert res["bottleneck_step"] == "reactions"
    assert "reaction:stomach pain" in res["term_suggestions"]
    pts = [x["term"] for x in res["term_suggestions"]["reaction:stomach pain"]["suggested_meddra_pts"]]
    assert "ABDOMINAL PAIN UPPER" in pts
    assert "ABDOMINAL PAIN" in pts
    assert "PRE-FLIGHT PHASE" in res["ai_guidance"]


def test_preflight_detects_brand_vs_generic_ambiguity_and_consumer_share() -> None:
    client = _FakeOpenFDAClient()
    spec = CustomQuerySpec(drug="Ozempic", country="JP")
    res = preflight_query(client, spec)  # type: ignore[arg-type]

    assert res["status"] == "needs_confirmation"
    assert res["final_matching_reports"] == 180
    assert res["drug_scope_info"]["detected_as"] == "brand_name"
    assert res["drug_scope_info"]["parent_generic_name"] == "SEMAGLUTIDE"
    issue_fields = {i["field"] for i in res["issues"]}
    assert "drug_scope" in issue_fields
    assert "reporter" in issue_fields  # 130/180 = 72.2% consumer


def test_resolve_terms_returns_sibling_brands_and_meddra_candidates() -> None:
    client = _FakeOpenFDAClient()
    res = resolve_terms(client, drug="Ozempic", reaction="stomach pain")  # type: ignore[arg-type]

    assert res["drug"]["parent_generic_name"] == "SEMAGLUTIDE"
    brands = [b["term"] for b in res["drug"]["sibling_brands"]]
    assert "WEGOVY" in brands
    assert res["reaction"]["exact_match_valid"] is False
    assert len(res["reaction"]["suggested_meddra_pts"]) >= 2


def test_run_custom_query_caps_preview_at_five_and_exports_all() -> None:
    client = _FakeOpenFDAClient()
    spec = CustomQuerySpec(drug="Semaglutide", drug_scope="generic", country="JP")

    # 1) Aggregate mode
    agg = run_custom_query(client, spec, group_by="reaction", max_items=50)  # type: ignore[arg-type]
    assert agg["mode"] == "aggregate"
    assert len(agg["preview_items"]) == 5
    assert len(agg["all_items"]) == 11
    assert "count=patient.reaction.reactionmeddrapt.exact" in agg["api_url"]
    assert "Public FDA FAERS reports matching" in agg["plain_explanation"]

    # 2) Cases mode: preview fetches only 5 records, while streaming CSV/JSON exports ALL records untruncated
    cases = run_custom_query(client, spec, group_by=None, max_items=50)  # type: ignore[arg-type]
    assert cases["mode"] == "cases"
    assert len(cases["preview_items"]) == 5
    assert cases["totals"]["streaming_full_export"] is True

    fake_study = {
        "id": "std_test_cq",
        "study_type": "custom_query",
        "title": "Custom Query: Semaglutide",
        "created_at": "2026-11-28T00:00:00Z",
        "payload": cases,
    }
    csv_out = "".join(stream_custom_query_csv(client, fake_study))  # type: ignore[arg-type]
    assert "safetyreportid" in csv_out
    assert "10008" in csv_out  # All 8 rows streamed, not just 5 preview!

    json_out = json.loads("".join(stream_custom_query_json(client, fake_study)))  # type: ignore[arg-type]
    assert len(json_out["items"]) == 8
    assert json_out["items"][-1]["safetyreportid"] == "10008"
    assert json_out["api_url"] == cases["api_url"]

    md_out = export_study_to_markdown(fake_study)
    assert "## Query Logic" in md_out

    html_out = export_study_to_snapshot_html(fake_study)
    assert "Confirmed openFDA Query" in html_out
    assert "Result Preview (Max 5)" in html_out


def test_iter_all_events_binary_date_sharding_above_25000(monkeypatch: Any) -> None:
    """Verify OpenFDAClient.iter_all_events splits date ranges when total > 25,000."""
    client = OpenFDAClient()
    shard_queries: list[str] = []

    def fake_request_json(
        base_url: str,
        search: str | None = None,
        count: str | None = None,
        limit: int | None = None,
        skip: int | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        s = search or ""
        # Full 2024 range exceeds 25,000 -> forces binary split into H1 and H2
        if "receivedate:[20240101+TO+20241231]" in s:
            return {"meta": {"results": {"total": 30000}}, "results": []}
        # Sub-shards each have 2 synthetic records
        if limit == 1:
            shard_queries.append(s)
            return {"meta": {"results": {"total": 2}}, "results": []}
        tag = "H1" if "20240101" in s else "H2"
        return {
            "meta": {"results": {"total": 2}},
            "results": [{"safetyreportid": f"{tag}-1"}, {"safetyreportid": f"{tag}-2"}],
        }

    monkeypatch.setattr(client, "_request_json", fake_request_json)
    rows = list(
        client.iter_all_events(
            'occurcountry:"US"+AND+receivedate:[20240101+TO+20241231]',
            date_from="2024-01-01",
            date_to="2024-12-31",
        )
    )
    assert len(rows) == 4
    assert [r["safetyreportid"] for r in rows] == ["H1-1", "H1-2", "H2-1", "H2-2"]
    assert len(shard_queries) == 2


def test_broad_query_hard_brake_in_preflight_and_execution() -> None:
    client = _FakeOpenFDAClient()

    # 1) Unanchored vague query (no drug, no reaction) -> preflight flags too_broad
    vague = CustomQuerySpec(serious_only=True)
    pf = preflight_query(client, vague)  # type: ignore[arg-type]
    assert pf["status"] == "too_broad"
    assert len(pf["narrowing_options"]) >= 2

    # 2) Broad raw-case query (> 5,000 matches, group_by=None) -> hard blocked by default!
    broad_drug = CustomQuerySpec(drug="Ozempic")
    blocked = run_custom_query(client, broad_drug, group_by=None, max_items=100)  # type: ignore[arg-type]
    assert blocked["status"] == "blocked_too_broad"
    assert blocked["total_matching_reports"] == 45000
    assert "token" in blocked["block_reason"].lower()
    assert "override" in blocked["override_option"].lower()
    assert "NEVER set `confirmed_broad=True`" in blocked["ai_guidance"]
    assert "api_key_recommendation" in blocked  # No API key on _FakeOpenFDAClient -> smart guide triggered!
    assert "open.fda.gov/apis/authentication" in blocked["api_key_recommendation"]["setup_guide"][0]
    assert "smooth paced mode" in blocked["api_key_recommendation"]["fallback_without_key"].lower()
    assert "all_items" not in blocked

    # 3) Switching to aggregated group_by OR setting confirmed_broad=True unlocks execution
    agg_ok = run_custom_query(client, broad_drug, group_by="reaction", max_items=20)  # type: ignore[arg-type]
    assert agg_ok["status"] == "ok"
    assert len(agg_ok["preview_items"]) == 5

    confirmed_ok = run_custom_query(
        client, broad_drug, group_by=None, max_items=20, confirmed_broad=True
    )  # type: ignore[arg-type]
    assert confirmed_ok["status"] == "ok"
    assert len(confirmed_ok["preview_items"]) == 5
