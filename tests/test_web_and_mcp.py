"""Integration smoke tests for FastAPI Web Companion and FastMCP tool definitions."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pvs_open.mcp_server import mcp
from pvs_open.web_api import create_app


def test_fastapi_health_and_studies(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PVS_OPEN_DATA_DIR", str(tmp_path))
    app = create_app()
    client = TestClient(app)

    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "narrative" in body["public_data_notice"].lower()

    list_resp = client.get("/api/studies")
    assert list_resp.status_code == 200
    assert list_resp.json()["studies"] == []

    mcp_resp = client.get("/api/mcp/status")
    assert mcp_resp.status_code == 200
    mcp_body = mcp_resp.json()
    clients = {c["client"] for c in mcp_body["clients"]}
    assert clients == {"antigravity", "codex", "claude_desktop", "cursor"}
    assert '"pvs-open"' in (mcp_body.get("config_json") or "")

    # Test lossless TOML upsert for ChatGPT / Codex config.toml
    from pvs_open.mcp_installer import _upsert_codex_toml

    sample_toml = 'model = "gpt-6.1"\nservice_tier = "priority"\n'
    updated = _upsert_codex_toml(sample_toml, {"command": r"C:\Apps\PVS-Open.exe", "args": ["mcp"]})
    assert 'model = "gpt-6.1"' in updated
    assert "[mcp_servers.pvs-open]" in updated
    assert 'args = ["mcp"]' in updated
    # Re-running replaces cleanly without duplicating the table
    updated_twice = _upsert_codex_toml(updated, {"command": r"C:\Apps\PVS-Open.exe", "args": ["mcp"]})
    assert updated_twice.count("[mcp_servers.pvs-open]") == 1

    save_key = client.post("/api/settings/api-key", json={"api_key": "testkey1234567890", "verify": False})
    assert save_key.status_code == 200
    assert save_key.json()["has_openfda_api_key"] is True
    assert save_key.json()["masked_key"] == "test••••7890"

    clear_key = client.post("/api/settings/api-key", json={"api_key": ""})
    assert clear_key.status_code == 200
    assert clear_key.json()["has_openfda_api_key"] is False

    # Clear cache endpoint works in local mode and reports db_size_bytes
    clear_cache = client.post("/api/cache/clear")
    assert clear_cache.status_code == 200
    assert "cleared_entries" in clear_cache.json()
    assert clear_cache.json()["db_size_bytes"] >= 0
    assert body["app"] == "pvs-open"
    assert "db_size_bytes" in body["workspace"]


def test_cloud_mode_guards_and_openapi(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("PVS_OPEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PVS_OPEN_CLOUD_MODE", "true")
    monkeypatch.setenv("PVS_OPEN_PUBLIC_URL", "https://pvs-open.example.com")
    monkeypatch.setenv("PVS_OPEN_RATE_LIMIT_PER_MIN", "30")
    app = create_app()
    client = TestClient(app)

    health = client.get("/api/health").json()
    assert health["cloud_mode"] is True
    assert health["mcp_endpoint"] == "https://pvs-open.example.com/mcp"
    assert health["openapi_url"] == "https://pvs-open.example.com/openapi.json"

    # Cloud mode blocks mutating server API key, deleting studies, clearing cache, shutdown, or writing local MCP files
    assert client.post("/api/settings/api-key", json={"api_key": "abc"}).status_code == 403
    assert client.post("/api/mcp/register?client=antigravity").status_code == 403
    assert client.delete("/api/studies/std_nonexistent").status_code == 403
    assert client.post("/api/cache/clear").status_code == 403
    assert client.post("/api/shutdown").status_code == 403
    assert client.get("/api/studies").json()["studies"] == []

    # OpenAPI schema advertises the public server URL for ChatGPT Custom GPT Actions
    schema = client.get("/openapi.json").json()
    assert schema["servers"][0]["url"] == "https://pvs-open.example.com"


def test_mcp_tools_registered() -> None:
    if hasattr(mcp, "_tool_manager"):
        tool_names = {t.name for t in mcp._tool_manager.list_tools()}
    else:
        import asyncio

        tools = asyncio.run(mcp.list_tools())
        tool_names = {t.name for t in tools}
    expected = {
        "openfda_help",
        "openfda_workspace_status",
        "openfda_explore_drug",
        "openfda_explore_event",
        "openfda_disproportionality",
        "openfda_screen_signals",
        "openfda_check_label",
        "openfda_analyze_cohort",
        "openfda_list_studies",
        "openfda_get_study",
        "openfda_export_study",
        "openfda_rerun_diff",
        "openfda_compare_drugs",
        "openfda_emerging_signals",
        "openfda_open_dashboard",
    }
    assert expected.issubset(tool_names)


def test_openfda_4xx_fast_fail_and_key_verification(monkeypatch, tmp_path) -> None:
    import httpx
    import pytest

    from pvs_open.openfda_client import OpenFDAClient, OpenFDAError

    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(
            403,
            json={"error": {"code": "API_KEY_INVALID", "message": "An invalid api_key was supplied."}},
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        fda = OpenFDAClient(api_key="bad_key", http_client=http_client)
        with pytest.raises(OpenFDAError) as exc_info:
            fda.count_total(search='patient.drug.medicinalproduct:"ASPIRIN"', use_cache=False)
        assert exc_info.value.status_code == 403
        assert exc_info.value.code == "API_KEY_INVALID"
        # Must fail fast on 403 without retrying 5 times
        assert calls["count"] == 1

        check = fda.verify_api_key("bad_key")
        assert check["valid"] is False
        assert check["status_code"] == 403

    # Also verify POST /api/settings/api-key rejects invalid keys and does not persist them
    monkeypatch.setenv("PVS_OPEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPENFDA_API_KEY", "")
    monkeypatch.setattr(
        OpenFDAClient,
        "verify_api_key",
        lambda self, key: {"valid": False, "status_code": 403, "message": "Invalid openFDA API key."},
    )
    app = create_app()
    client = TestClient(app)
    resp = client.post("/api/settings/api-key", json={"api_key": "badkey123456"})
    assert resp.status_code == 400
    assert "Invalid openFDA API key" in resp.json()["detail"]
    assert client.get("/api/settings").json()["has_openfda_api_key"] is False
    assert not (tmp_path / "settings.json").exists()


def test_storage_cache_pruning_and_runtime_state(tmp_path) -> None:
    import os

    from pvs_open.config import clear_runtime_state, read_runtime_state, write_runtime_state
    from pvs_open.storage import StudyStore

    store = StudyStore(tmp_path / "test.db", cache_ttl_seconds=3600)
    for i in range(5):
        store.set_cached("https://api.fda.gov/drug/event.json", f"sig_{i}", {"i": i})
    assert store.stats()["cached_queries"] == 5

    removed = store.prune_cache(max_entries=2)
    assert removed == 3
    assert store.stats()["cached_queries"] == 2

    cleared = store.clear_all_cache(vacuum=True)
    assert cleared["cleared_entries"] == 2
    assert store.stats()["cached_queries"] == 0

    # Runtime state write / read / pid-safe clear
    write_runtime_state(tmp_path, "127.0.0.1", 8791)
    rt = read_runtime_state(tmp_path)
    assert rt is not None
    assert rt["port"] == 8791
    clear_runtime_state(tmp_path, expected_pid=os.getpid() + 99999)
    assert read_runtime_state(tmp_path) is not None  # wrong pid does not remove
    clear_runtime_state(tmp_path, expected_pid=os.getpid())
    assert read_runtime_state(tmp_path) is None


def test_mcp_multi_client_and_path_drift_detection(monkeypatch, tmp_path) -> None:
    import json

    from pvs_open.mcp_installer import (
        build_generic_mcp_config_json,
        inspect_mcp_clients,
        register_mcp_client,
    )

    # Redirect HOME / APPDATA into tmp_path so tests never touch user config files
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))

    old_exe = str(tmp_path / "old_folder" / "PVS-Open.exe")
    new_exe = str(tmp_path / "new_folder" / "PVS-Open.exe")

    # Register all 4 clients pointing to old_exe
    for client_name in ("antigravity", "codex", "claude_desktop", "cursor"):
        res = register_mcp_client(client_name, python_executable=old_exe)
        assert res["registered"] is True

    # Inspecting with old_exe -> registered, no path drift
    statuses_ok = {s["client"]: s for s in inspect_mcp_clients(python_executable=old_exe)}
    for client_name in ("antigravity", "codex", "claude_desktop", "cursor"):
        assert statuses_ok[client_name]["registered"] is True
        assert statuses_ok[client_name]["path_mismatch"] is False

    # Inspecting with new_exe -> path drift detected on both JSON and TOML clients
    statuses_drift = {s["client"]: s for s in inspect_mcp_clients(python_executable=new_exe)}
    for client_name in ("antigravity", "codex", "claude_desktop", "cursor"):
        assert statuses_drift[client_name]["registered"] is True
        assert statuses_drift[client_name]["path_mismatch"] is True

    # Generic JSON snippet is valid JSON with expected command
    snippet = json.loads(build_generic_mcp_config_json(python_executable=new_exe))
    assert "pvs-open" in snippet["mcpServers"]
    assert snippet["mcpServers"]["pvs-open"]["args"] == ["-m", "pvs_open.cli", "mcp"]


def test_offline_html_snapshot_all_nine_study_types() -> None:
    from pvs_open.snapshot_html import export_study_to_snapshot_html

    samples = [
        ("disproportionality", {"overall": {"ror": 5.2, "prr": 4.8, "ic025": 1.9, "signal_strength": "Strong", "contingency": {"a": 120, "N": 100000}}, "label_check": {"labeled_status": "LABELED"}}),
        ("signal_screening", {"totals": {"positive_signals": 3, "screened_pts": 10}, "signals": [{"event_pt": "Nausea", "ror": 3.1, "case_count": 50, "ic025": 1.1, "signal_strength": "Moderate", "labeled_status": "LABELED"}]}),
        ("drug_exploration", {"totals": {"total_reports": 500, "serious_pct": 40, "fatal_reports": 5}, "top_reactions": [{"term": "Nausea", "count": 90}], "top_countries": [{"term": "US", "count": 300}]}),
        ("event_exploration", {"totals": {"total_reports": 400, "serious_pct": 50, "fatal_reports": 10}, "top_drugs": [{"term": "SEMAGLUTIDE", "count": 120}], "top_countries": [{"term": "US", "count": 250}]}),
        ("drug_comparison", {"drug_a": "LISINOPRIL", "drug_b": "LOSARTAN", "comparison": {"higher_drug": "LISINOPRIL", "higher_multiplier": 2.5, "cases_a": 100, "cases_b": 40, "label_a": "LABELED", "label_b": "LABELED"}, "result_a": {"overall": {"ror": 5.0, "ic025": 2.0}}, "result_b": {"overall": {"ror": 2.0, "ic025": 0.5}}}),
        ("emerging_signals", {"totals": {"newly_emerging_count": 2, "surging_count": 3, "unmatched_label_count": 1}, "surging_events": [{"event_pt": "Ileus", "recent_count": 30, "share_ratio": 3.2}], "unmatched_events": [{"event_pt": "Ileus", "recent_count": 30, "recent_ror": 4.1}], "provenance": {"windows": {"recent": {"from": "2025-01-01", "to": "2025-12-31"}, "prior": {"from": "2023-01-01", "to": "2024-12-31"}}, "verifiable_urls": {}}}),
        ("temporal_diff", {"baseline_created_at": "2025-01-01T00:00:00Z", "diff": {"delta_cases": 15, "delta_ror": 0.4, "label_changed": False, "baseline_cases": 100, "baseline_ror": 3.1, "current_cases": 115, "current_ror": 3.5}}),
        ("custom_query", {"plain_explanation": "Reports for SEMAGLUTIDE", "api_url": "https://api.fda.gov/drug/event.json", "columns": [{"key": "safetyreportid", "label": "Report ID"}], "preview_items": [{"safetyreportid": "1001"}], "totals": {"fetched_items": 1, "total_matching_reports": 1}}),
        ("cohort_analysis", {"time_to_onset": {"median_days": 14, "valid_n": 25}, "deduplication": {"unique_cases_analyzed": 80}, "demographics": {"median_age_years": 54, "sex_distribution": {"Female": 48, "Male": 32}}, "top_co_medications": [{"drug": "METFORMIN", "count": 22}]}),
    ]

    for stype, payload in samples:
        html_out = export_study_to_snapshot_html(
            {
                "id": f"std_{stype}",
                "study_type": stype,
                "title": f"Sample {stype}",
                "drug": "SEMAGLUTIDE",
                "event_pt": "Pancreatitis",
                "created_at": "2026-11-29T00:00:00Z",
                "payload": payload,
            }
        )
        assert "<!doctype html>" in html_out
        assert f"Sample {stype}" in html_out
        if stype == "cohort_analysis":
            assert "54y" in html_out
            assert "60% F / 40% M" in html_out
            assert "METFORMIN" in html_out


def test_streaming_export_handles_midstream_interruption() -> None:
    import json

    from pvs_open.query_copilot import stream_custom_query_csv, stream_custom_query_json

    class FailingClient:
        def iter_all_events(self, *args, **kwargs):
            yield {"safetyreportid": "90001", "receivedate": "20250501", "patient": {"reaction": [{"reactionmeddrapt": "Nausea"}]}}
            raise RuntimeError("upstream connection reset")

    study = {
        "id": "std_stream_err",
        "title": "Custom Query: SEMAGLUTIDE",
        "created_at": "2026-11-29T00:00:00Z",
        "payload": {
            "mode": "cases",
            "search_expression": 'patient.drug.medicinalproduct:"SEMAGLUTIDE"',
            "query_spec": {"drug": "SEMAGLUTIDE"},
            "totals": {"total_matching_reports": 5000},
        },
    }

    csv_text = "".join(stream_custom_query_csv(FailingClient(), study))
    assert "90001" in csv_text
    assert "DOWNLOAD_INCOMPLETE" in csv_text
    assert "upstream connection reset" in csv_text

    json_text = "".join(stream_custom_query_json(FailingClient(), study))
    parsed = json.loads(json_text)
    assert parsed["download_complete"] is False
    assert "upstream connection reset" in parsed["download_error"]
    assert len(parsed["items"]) == 1
    assert parsed["items"][0]["safetyreportid"] == "90001"
