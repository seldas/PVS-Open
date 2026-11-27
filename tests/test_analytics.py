"""Unit tests for openFDA client helpers, disproportionality math, label check, and cohort analytics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pvs_open.analytics import (
    analyze_cohort,
    check_drug_label,
    compute_2x2_metrics,
    export_study_to_csv,
    export_study_to_markdown,
    rerun_and_diff_study,
    run_disproportionality,
)
from pvs_open.openfda_client import QueryFilter, build_drug_clause, build_filter_clauses
from pvs_open.snapshot_html import export_study_to_snapshot_html
from pvs_open.storage import StudyStore


class FakeOpenFDAClient:
    """Deterministic stub client for offline testing."""

    def __init__(self) -> None:
        self.count_map: dict[str, int] = {}
        self.labels: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []

    def count_total(self, search: str | None = None) -> int:
        if not search:
            return 10_000_000
        if "Pancreatitis" in search and "SEMAGLUTIDE" in search:
            return 450
        if "SEMAGLUTIDE" in search:
            return 30_000
        if "Pancreatitis" in search:
            return 40_000
        return 10_000_000

    def fetch_drug_labels(self, drug: str, limit: int = 5) -> list[dict[str, Any]]:
        return self.labels

    def fetch_events(self, search: str, max_records: int = 100) -> dict[str, Any]:
        return {
            "total": len(self.events),
            "fetched": len(self.events),
            "results": self.events,
            "query": search,
        }


def test_2x2_disproportionality_strong_signal() -> None:
    metrics = compute_2x2_metrics(a=450, drug_total=30_000, event_total=40_000, grand_total=10_000_000)
    assert metrics["contingency"]["a"] == 450
    assert metrics["ror"] is not None and metrics["ror"] > 3.5
    assert metrics["ror_ci_95"][0] > 1.0
    assert metrics["prr"] is not None and metrics["prr"] > 3.5
    assert metrics["chi2_yates"] is not None and metrics["chi2_yates"] > 100
    assert metrics["ic025"] is not None and metrics["ic025"] > 0
    assert metrics["signal_detected"] is True
    assert metrics["signal_strength"] == "Strong"


def test_2x2_disproportionality_no_signal() -> None:
    metrics = compute_2x2_metrics(a=2, drug_total=50_000, event_total=50_000, grand_total=10_000_000)
    assert metrics["signal_detected"] is False
    assert metrics["signal_strength"] == "None"


def test_query_builders() -> None:
    clause = build_drug_clause("Semaglutide", suspect_only=True)
    assert "SEMAGLUTIDE" in clause
    assert "patient.drug.drugcharacterization:1" in clause

    qf = QueryFilter(date_from="2023-01-01", date_to="2024-12-31", serious_only=True, sex="female", country="US")
    clauses = build_filter_clauses(qf)
    assert "receivedate:[20230101+TO+20241231]" in clauses
    assert "serious:1" in clauses
    assert "patient.patientsex:2" in clauses
    assert 'occurcountry:"US"' in clauses


def test_label_cross_check() -> None:
    fake = FakeOpenFDAClient()
    fake.labels = [
        {
            "openfda": {"brand_name": ["OZEMPIC"], "generic_name": ["SEMAGLUTIDE"], "manufacturer_name": ["Novo Nordisk"]},
            "boxed_warning": ["Risk of thyroid C-cell tumors."],
            "warnings_and_cautions": ["Acute pancreatitis, including fatal and non-fatal hemorrhagic pancreatitis, has been observed."],
            "adverse_reactions": ["Nausea, vomiting, diarrhea."],
        }
    ]
    res_warn = check_drug_label(fake, "SEMAGLUTIDE", "Pancreatitis")  # type: ignore[arg-type]
    assert res_warn["labeled_status"] == "LABELED_WARNING"
    assert res_warn["is_labeled"] is True

    # UK MedDRA spelling "DIARRHOEA" must match US FDA SPL "diarrhea"
    res_uk = check_drug_label(fake, "SEMAGLUTIDE", "DIARRHOEA")  # type: ignore[arg-type]
    assert res_uk["labeled_status"] == "LABELED_ADVERSE_REACTION"
    assert res_uk["is_labeled"] is True

    res_unlabeled = check_drug_label(fake, "SEMAGLUTIDE", "Optic ischaemic neuropathy")  # type: ignore[arg-type]
    assert res_unlabeled["labeled_status"] == "UNLABELED"
    assert res_unlabeled["is_labeled"] is False


def test_cohort_dedup_tto_and_exports(tmp_path: Path) -> None:
    fake = FakeOpenFDAClient()
    fake.events = [
        # Duplicate safetyreportid with lower version (should be dropped)
        {
            "safetyreportid": "1001",
            "safetyreportversion": "1",
            "receivedate": "20240210",
            "occurcountry": "US",
            "serious": "1",
            "patient": {
                "patientsex": "2",
                "patientonsetage": "54",
                "patientonsetageunit": "801",
                "reaction": [{"reactionmeddrapt": "Pancreatitis", "reactionoutcome": "1"}],
                "drug": [{"medicinalproduct": "SEMAGLUTIDE", "drugcharacterization": "1", "drugstartdate": "20240101"}],
            },
        },
        # Newer version of 1001 (should be kept; TTO = 40 days)
        {
            "safetyreportid": "1001",
            "safetyreportversion": "2",
            "receivedate": "20240210",
            "occurcountry": "US",
            "serious": "1",
            "seriousnesshospitalization": "1",
            "primarysource": {"qualification": "1"},
            "patient": {
                "patientsex": "2",
                "patientonsetage": "54",
                "patientonsetageunit": "801",
                "reaction": [
                    {"reactionmeddrapt": "Pancreatitis", "reactionoutcome": "1"},
                    {"reactionmeddrapt": "Nausea", "reactionoutcome": "1"},
                ],
                "drug": [
                    {
                        "medicinalproduct": "SEMAGLUTIDE",
                        "drugcharacterization": "1",
                        "drugstartdate": "20240101",
                        "actiondrug": "1",
                        "drugrecurreadministration": "1",
                    },
                    {"medicinalproduct": "METFORMIN", "drugcharacterization": "2"},
                ],
            },
        },
        # Second unique case (TTO = 10 days)
        {
            "safetyreportid": "1002",
            "safetyreportversion": "1",
            "receivedate": "20240311",
            "occurcountry": "GB",
            "serious": "1",
            "patient": {
                "patientsex": "1",
                "patientonsetage": "62",
                "patientonsetageunit": "801",
                "reaction": [{"reactionmeddrapt": "Pancreatitis", "reactionoutcome": "2"}],
                "drug": [
                    {
                        "medicinalproduct": "SEMAGLUTIDE",
                        "drugcharacterization": "1",
                        "drugstartdate": "20240301",
                        "actiondrug": "1",
                    }
                ],
            },
        },
    ]

    cohort = analyze_cohort(fake, "SEMAGLUTIDE", "Pancreatitis")  # type: ignore[arg-type]
    assert cohort["deduplication"]["version_duplicates_removed"] == 1
    assert cohort["deduplication"]["unique_cases_analyzed"] == 2
    assert cohort["time_to_onset"]["valid_n"] == 2
    assert cohort["time_to_onset"]["median_days"] == 25.0
    assert cohort["dechallenge_action"][0]["label"] == "Drug withdrawn"
    assert cohort["rechallenge"][0]["label"] == "Positive rechallenge (recurred)"

    store = StudyStore(tmp_path / "test.db")
    saved = store.save_study(
        study_type="cohort_analysis",
        title="Cohort Analysis: SEMAGLUTIDE -> Pancreatitis",
        drug="SEMAGLUTIDE",
        event_pt="Pancreatitis",
        filters={},
        summary={"unique_cases_analyzed": 2},
        payload=cohort,
    )
    loaded = store.get_study(saved["id"])
    assert loaded is not None
    csv_text = export_study_to_csv(loaded)
    assert "1001" in csv_text and "1002" in csv_text
    md_text = export_study_to_markdown(loaded)
    assert "Median Time-to-Onset" in md_text

    disprop = run_disproportionality(fake, "SEMAGLUTIDE", "Pancreatitis", include_label_check=False)  # type: ignore[arg-type]
    assert disprop["overall"]["signal_strength"] == "Strong"

    # Snapshot HTML export must be standalone, conservative, and link to PVS
    snap_html = export_study_to_snapshot_html(loaded)
    assert "<!doctype html>" in snap_html.lower()
    assert "not medical advice" in snap_html.lower()
    assert "github.com/seldas/PVS" in snap_html

    # Temporal diff against a saved baseline disproportionality study
    baseline_saved = store.save_study(
        study_type="disproportionality",
        title="2x2 Signal: SEMAGLUTIDE -> Pancreatitis",
        drug="SEMAGLUTIDE",
        event_pt="Pancreatitis",
        filters={},
        summary={"cases_a": 400},
        payload={
            "overall": {"contingency": {"a": 400}, "ror": 3.2, "ic025": 1.5},
            "label_check": {"labeled_status": "UNLABELED"},
        },
    )
    baseline_full = store.get_study(baseline_saved["id"])
    assert baseline_full is not None

    # Use a stub client that supports rerun_and_diff_study
    from pvs_open.openfda_client import OpenFDAClient

    class StubClient(OpenFDAClient):
        def count_total(self, search=None, use_cache=True):
            return fake.count_total(search)

        def fetch_drug_labels(self, drug, limit=5):
            return fake.labels

    # Patch OpenFDAClient inside analytics for offline diff test
    import pvs_open.analytics as analytics_mod

    orig_cls = analytics_mod.OpenFDAClient
    analytics_mod.OpenFDAClient = StubClient  # type: ignore[misc]
    try:
        diff_res = rerun_and_diff_study(StubClient(), baseline_full)
        assert diff_res["study_type"] == "temporal_diff"
        assert diff_res["diff"]["delta_cases"] == 50
    finally:
        analytics_mod.OpenFDAClient = orig_cls  # type: ignore[misc]
