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
    clients = {c["client"] for c in mcp_resp.json()["clients"]}
    assert clients == {"antigravity", "codex"}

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

    save_key = client.post("/api/settings/api-key", json={"api_key": "testkey1234567890"})
    assert save_key.status_code == 200
    assert save_key.json()["has_openfda_api_key"] is True
    assert save_key.json()["masked_key"] == "test••••7890"

    clear_key = client.post("/api/settings/api-key", json={"api_key": ""})
    assert clear_key.status_code == 200
    assert clear_key.json()["has_openfda_api_key"] is False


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

    # Cloud mode blocks mutating server API key, deleting studies, or writing local MCP files
    assert client.post("/api/settings/api-key", json={"api_key": "abc"}).status_code == 403
    assert client.post("/api/mcp/register?client=antigravity").status_code == 403
    assert client.delete("/api/studies/std_nonexistent").status_code == 403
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
