"""FastMCP server exposing AI-native openFDA FAERS pharmacovigilance tools."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import webbrowser
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # pragma: no cover - compatibility with mcp 1.x
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from pvs_open import __version__
from pvs_open.analytics import (
    analyze_cohort,
    analyze_emerging_signals,
    check_drug_label,
    compare_drugs,
    explore_drug,
    explore_event,
    export_study_to_csv,
    export_study_to_markdown,
    rerun_and_diff_study,
    run_disproportionality,
    screen_drug_signals,
)
from pvs_open.config import get_settings, is_frozen
from pvs_open.openfda_client import PUBLIC_DATA_NOTICE, OpenFDAClient, QueryFilter
from pvs_open.snapshot_html import export_study_to_snapshot_html
from pvs_open.storage import StudyStore

mcp = _MCPServer(
    "PVS-Open",
    instructions=(
        "AI-native public openFDA FAERS pharmacovigilance explorer. "
        "Note: Public openFDA data excludes clinical narratives; focus on structured epidemiology, "
        "2x2 disproportionality (ROR, PRR, IC025, Chi2), SPL label cross-checking, "
        "time-to-onset (TTO), emerging reporting patterns, and head-to-head drug comparisons. "
        "HELP COMMAND TRIGGER: Whenever the user types `#PVS-Open`, `#PVS-Open --help`, `pvs-open --help`, "
        "`pvs-open help`, or asks what PVS-Open can do, immediately call `openfda_help` and present its "
        "overview and guided starter questions in English (unless the user explicitly asks for another language). "
        "IMPORTANT PRESENTATION RULE: Every analytical tool returns a live `dashboard_url` "
        "(e.g. http://127.0.0.1:8788/?study=std_...). You MUST always include the clickable "
        "`dashboard_url` in your response so the user can immediately view the interactive "
        "Scroll Animation visual report or export an offline HTML snapshot."
    ),
)


def _runtime() -> tuple[Any, StudyStore, OpenFDAClient]:
    settings = get_settings()
    store = StudyStore(settings.db_path, cache_ttl_seconds=settings.cache_ttl_seconds)
    client = OpenFDAClient(store=store, api_key=settings.openfda_api_key)
    return settings, store, client


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _ensure_web_server_running(host: str, port: int) -> bool:
    """Start localhost uvicorn web companion in the background if not already listening."""
    if _is_port_open(host, port):
        return True

    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)

    cmd = (
        [sys.executable, "serve", "--host", host, "--port", str(port)]
        if is_frozen()
        else [sys.executable, "-m", "pvs_open.cli", "serve", "--host", host, "--port", str(port)]
    )
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    for _ in range(25):
        if _is_port_open(host, port):
            return True
        time.sleep(0.2)
    return False


def _dashboard_url(
    host: str,
    port: int,
    study_id: str | None = None,
    ensure_running: bool = False,
    settings: Any | None = None,
) -> str:
    cfg = settings or get_settings()
    if cfg.public_url:
        base = cfg.public_url
    else:
        if ensure_running and not cfg.cloud_mode:
            _ensure_web_server_running(host, port)
        base = f"http://{host}:{port}"
    return f"{base}/?study={study_id}" if study_id else base


def _to_json(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


@mcp.tool()
def openfda_help() -> str:
    """
    Return a plain-language English overview of what PVS-Open can do, live workspace status,
    and guided starter prompts. Call this whenever the user types `#PVS-Open`, `#PVS-Open --help`,
    `pvs-open help`, or asks how to get started. Respond in English by default unless the user
    explicitly requests another language.
    """
    settings, store, _ = _runtime()
    stats = store.stats()
    recent = store.list_studies(limit=3)
    base_url = _dashboard_url(settings.host, settings.port, ensure_running=not settings.cloud_mode, settings=settings)
    quota_label = "120,000/day (API key active)" if settings.openfda_api_key else "1,000/day (default)"

    recent_lines = ""
    if recent:
        items = "\n".join(
            f"- [{st['title']}]({_dashboard_url(settings.host, settings.port, st['id'], settings=settings)})"
            for st in recent
        )
        recent_lines = f"\n### Recent Saved Studies\n{items}\n"

    help_md = (
        "## Welcome to **PVS-Open**\n"
        "Explore public FDA medication safety reports through conversation — every answer comes with an interactive, "
        "scroll-through visual story you can open in your browser or save as an offline webpage.\n\n"
        f"**Workspace Status:** {stats['total_studies']} saved studies · API Quota: {quota_label} · "
        f"[Open Visual Companion]({base_url})\n"
        f"{recent_lines}\n"
        "### What I Can Help You Explore\n"
        "1. **Medication Overview** — Top reported side effects, reporting countries, and trends for any drug.\n"
        "2. **Side-by-Side Comparison (VS)** — Compare two medications on the same side effect and see how their FDA labels differ.\n"
        "3. **Emerging Safety Radar** — Spot side effects that have recently surged compared to prior years, with verifiable links back to raw FDA data.\n"
        "4. **Side Effect Reverse Lookup** — Start from a side effect and see which medications are most frequently reported with it.\n"
        "5. **Onset Timing & Patient Profile** — See how many days after starting a medication an event is typically reported, plus patient age, sex split, and common co-medications.\n"
        "6. **Re-check & Track Changes** — Re-run any saved study to see what changed in newer FDA data.\n\n"
        "### Try Starting With One of These\n"
        '- *"Compare **Lisinopril** and **Losartan** for **Angioedema**."*\n'
        '- *"What new or surging side effects showed up for **Semaglutide** in 2025?"*\n'
        '- *"Show me the most reported side effects for **Semaglutide** in 2025."*\n'
        '- *"How many days after starting **Semaglutide** is **Pancreatitis** usually reported?"*\n'
        '- *"Which medications are most frequently reported with **Pancreatitis**?"*\n\n'
        "**How would you like to start?** Tell me a medication name (or pick any example above) and we'll jump right in."
    )

    return _to_json(
        {
            "language_default": "English (unless the user explicitly asks for another language)",
            "dashboard_url": base_url,
            "total_studies": stats["total_studies"],
            "quota": quota_label,
            "help_markdown": help_md,
        }
    )


@mcp.prompt(
    name="pvs_open_help",
    description="Show an overview of what PVS-Open can do and guide the user with starter questions.",
)
def pvs_open_help_prompt() -> str:
    return (
        "Call `openfda_help` and present its `help_markdown` overview cleanly in English "
        "(unless the user asked for another language) to help them get started with PVS-Open."
    )


@mcp.tool()
def openfda_workspace_status() -> str:
    """Inspect PVS-Open workspace status, openFDA API key configuration, saved study count, and web companion availability."""
    settings, store, _ = _runtime()
    return _to_json(
        {
            "version": __version__,
            "public_data_notice": PUBLIC_DATA_NOTICE,
            "has_openfda_api_key": bool(settings.openfda_api_key),
            "web_companion_url": _dashboard_url(settings.host, settings.port),
            "web_companion_running": _is_port_open(settings.host, settings.port),
            "workspace": store.stats(),
            "recent_studies": store.list_studies(limit=5),
        }
    )


@mcp.tool()
def openfda_explore_drug(
    drug: str,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    suspect_only: bool = False,
    sex: str | None = None,
    country: str | None = None,
    top_n: int = 20,
) -> str:
    """
    Explore a drug's public FAERS safety profile via fast openFDA count aggregations.
    Returns total/serious/fatal counts, top MedDRA PTs, annual reporting trend, demographics, countries, and reporter types.
    Saves the study locally for inspection in the Web Companion.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(
        date_from=date_from,
        date_to=date_to,
        serious_only=serious_only,
        suspect_only=suspect_only,
        sex=sex,
        country=country,
    )
    result = explore_drug(client, drug, qf=qf, top_n=top_n)
    saved = store.save_study(
        study_type="drug_exploration",
        title=f"Drug Profile: {drug}",
        drug=drug,
        event_pt=None,
        filters=qf.to_dict(),
        summary=result["totals"],
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **result,
        }
    )


@mcp.tool()
def openfda_explore_event(
    event_pt: str,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    top_n: int = 20,
) -> str:
    """
    Explore a MedDRA Preferred Term (adverse event) across public openFDA FAERS.
    Returns total/serious/fatal counts, top associated drugs, annual trend, and top reporting countries.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(date_from=date_from, date_to=date_to, serious_only=serious_only)
    result = explore_event(client, event_pt, qf=qf, top_n=top_n)
    saved = store.save_study(
        study_type="event_exploration",
        title=f"Event Profile: {event_pt}",
        drug=None,
        event_pt=event_pt,
        filters=qf.to_dict(),
        summary=result["totals"],
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **result,
        }
    )


@mcp.tool()
def openfda_disproportionality(
    drug: str,
    event_pt: str,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    suspect_only: bool = False,
    sex: str | None = None,
    country: str | None = None,
    stratify_by: str | None = None,
    include_label_check: bool = True,
) -> str:
    """
    Compute live database-wide 2x2 disproportionality metrics (ROR with 95% CI, PRR, Yates Chi2, WHO-UMC IC & IC025)
    directly against openFDA FAERS, with optional stratification (`year`, `sex`, `age_group`, `seriousness`)
    and automatic FDA Drug Label cross-checking.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(
        date_from=date_from,
        date_to=date_to,
        serious_only=serious_only,
        suspect_only=suspect_only,
        sex=sex,
        country=country,
    )
    result = run_disproportionality(
        client,
        drug=drug,
        event_pt=event_pt,
        qf=qf,
        stratify_by=stratify_by,
        include_label_check=include_label_check,
    )
    ov = result["overall"]
    summary = {
        "cases_a": ov["contingency"]["a"],
        "ror": ov["ror"],
        "prr": ov["prr"],
        "ic025": ov["ic025"],
        "signal_strength": ov["signal_strength"],
        "labeled_status": (result.get("label_check") or {}).get("labeled_status"),
    }
    saved = store.save_study(
        study_type="disproportionality",
        title=f"2x2 Signal: {drug} -> {event_pt}",
        drug=drug,
        event_pt=event_pt,
        filters=qf.to_dict(),
        summary=summary,
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **result,
        }
    )


@mcp.tool()
def openfda_screen_signals(
    drug: str,
    top_n: int = 12,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    suspect_only: bool = True,
    check_labels: bool = True,
) -> str:
    """
    Batch disproportionality screening across the top N reported MedDRA PTs for a drug.
    Computes ROR, PRR, Chi2, and IC025 for each PT, checks FDA SPL drug labeling,
    and ranks potential unlabeled safety signals first.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(
        date_from=date_from,
        date_to=date_to,
        serious_only=serious_only,
        suspect_only=suspect_only,
    )
    result = screen_drug_signals(client, drug=drug, qf=qf, top_n=top_n, check_labels=check_labels)
    saved = store.save_study(
        study_type="signal_screening",
        title=f"Signal Screening: {drug} (Top {top_n})",
        drug=drug,
        event_pt=None,
        filters=qf.to_dict(),
        summary=result["totals"],
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **result,
        }
    )


@mcp.tool()
def openfda_check_label(drug: str, event_pt: str) -> str:
    """
    Cross-check whether a MedDRA Preferred Term appears in the FDA SPL product label
    (Boxed Warning, Warnings and Precautions, Contraindications, or Adverse Reactions).
    """
    _, _, client = _runtime()
    return _to_json(check_drug_label(client, drug, event_pt))


@mcp.tool()
def openfda_analyze_cohort(
    drug: str,
    event_pt: str | None = None,
    max_cases: int = 150,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    suspect_only: bool = False,
    sex: str | None = None,
    country: str | None = None,
) -> str:
    """
    Fetch structured public FAERS case records (up to max_cases, max 1000), deduplicate by safetyreportid
    (retaining highest safetyreportversion), and compute:
      - Time-to-Onset (TTO) median, IQR, and clinical buckets
      - Structured Dechallenge (actiondrug) and Rechallenge (drugrecurreadministration) counts
      - Demographics, Seriousness, Outcomes, Co-medications, Co-occurring PTs, and Case Line-Listing
    Note: Narratives are not present in public openFDA FAERS data.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(
        date_from=date_from,
        date_to=date_to,
        serious_only=serious_only,
        suspect_only=suspect_only,
        sex=sex,
        country=country,
    )
    result = analyze_cohort(client, drug=drug, event_pt=event_pt, qf=qf, max_cases=max_cases)
    summary = {
        "total_matching_openfda": result["deduplication"]["total_matching_openfda"],
        "unique_cases_analyzed": result["deduplication"]["unique_cases_analyzed"],
        "median_tto_days": result["time_to_onset"]["median_days"],
        "median_age_years": result["demographics"]["median_age_years"],
    }
    label = f"{drug} -> {event_pt}" if event_pt else drug
    saved = store.save_study(
        study_type="cohort_analysis",
        title=f"Cohort Analysis: {label}",
        drug=drug,
        event_pt=event_pt,
        filters=qf.to_dict(),
        summary=summary,
        payload=result,
    )
    # Return full analytics + top 15 sample cases to keep LLM context crisp (all cases are stored in SQLite for web view)
    compact = dict(result)
    compact["sample_cases_preview"] = result["cases"][:15]
    compact["total_cases_saved_in_study"] = len(result["cases"])
    del compact["cases"]

    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **compact,
        }
    )


@mcp.tool()
def openfda_list_studies(limit: int = 20, study_type: str | None = None) -> str:
    """List saved openFDA surveillance studies stored in the local PVSOpenData workspace."""
    settings, store, _ = _runtime()
    studies = store.list_studies(limit=limit, study_type=study_type)
    for st in studies:
        st["dashboard_url"] = _dashboard_url(settings.host, settings.port, st["id"])
    return _to_json({"studies": studies})


@mcp.tool()
def openfda_get_study(study_id: str) -> str:
    """Retrieve a previously saved study by study_id."""
    settings, store, _ = _runtime()
    study = store.get_study(study_id)
    if not study:
        return _to_json({"error": f"Study '{study_id}' not found."})
    study["dashboard_url"] = _dashboard_url(settings.host, settings.port, study_id)
    return _to_json(study)


@mcp.tool()
def openfda_export_study(study_id: str, fmt: str = "html") -> str:
    """Export a saved study to PVSOpenData/exports/ as a standalone interactive HTML snapshot, Markdown brief, or CSV."""
    settings, store, _ = _runtime()
    study = store.get_study(study_id)
    if not study:
        return _to_json({"error": f"Study '{study_id}' not found."})

    norm = fmt.lower().strip()
    if norm == "html":
        ext = "html"
        content = export_study_to_snapshot_html(study)
    elif norm == "markdown":
        ext = "md"
        content = export_study_to_markdown(study)
    else:
        ext = "csv"
        content = export_study_to_csv(study)

    out_path = settings.exports_dir / f"{study_id}.{ext}"
    out_path.write_text(content, encoding="utf-8")
    return _to_json(
        {
            "study_id": study_id,
            "format": ext,
            "export_path": str(out_path),
            "bytes_written": len(content.encode("utf-8")),
        }
    )


@mcp.tool()
def openfda_rerun_diff(study_id: str) -> str:
    """
    Re-execute a previously saved disproportionality or drug_exploration study against live openFDA
    and compute a longitudinal diff (delta cases, delta ROR, delta IC025, and FDA label status changes).
    """
    settings, store, client = _runtime()
    baseline = store.get_study(study_id)
    if not baseline:
        return _to_json({"error": f"Study '{study_id}' not found."})

    diff_payload = rerun_and_diff_study(client, baseline)
    saved = store.save_study(
        study_type="temporal_diff",
        title=f"Diff: {baseline['title']}",
        drug=baseline.get("drug"),
        event_pt=baseline.get("event_pt"),
        filters=baseline.get("filters") or {},
        summary=diff_payload["diff"],
        payload=diff_payload,
        parent_study_id=study_id,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "parent_study_id": study_id,
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **diff_payload,
        }
    )


@mcp.tool()
def openfda_compare_drugs(
    drug_a: str,
    drug_b: str,
    event_pt: str,
    date_from: str | None = None,
    date_to: str | None = None,
    serious_only: bool = False,
    suspect_only: bool = True,
    include_label_check: bool = True,
) -> str:
    """
    Run a head-to-head openFDA FAERS disproportionality & FDA label comparison between two drugs
    for the same MedDRA Preferred Term under identical filters.
    Saves a unified `drug_comparison` study and returns a clickable `dashboard_url`.
    """
    settings, store, client = _runtime()
    qf = QueryFilter(
        date_from=date_from,
        date_to=date_to,
        serious_only=serious_only,
        suspect_only=suspect_only,
    )
    result = compare_drugs(
        client,
        drug_a=drug_a,
        drug_b=drug_b,
        event_pt=event_pt,
        qf=qf,
        include_label_check=include_label_check,
    )
    saved = store.save_study(
        study_type="drug_comparison",
        title=f"{drug_a} vs {drug_b} -> {event_pt}",
        drug=f"{drug_a} vs {drug_b}",
        event_pt=event_pt,
        filters=qf.to_dict(),
        summary=result["comparison"],
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True),
            **result,
        }
    )


@mcp.tool()
def openfda_emerging_signals(
    drug: str,
    recent_from: str = "2025-01-01",
    recent_to: str = "2025-12-31",
    prior_from: str = "2023-01-01",
    prior_to: str = "2024-12-31",
    suspect_only: bool = True,
    top_n: int = 15,
) -> str:
    """
    Zero-hallucination Emerging AE Radar: compares a drug's Recent Window vs. Prior Baseline Window
    in live openFDA FAERS to identify surging reporting shares and events not exact-matched in the FDA SPL label.
    Returns exact counts, share-surge ratios, recent ROR/IC025, verifiable openFDA query URLs, SPL set_id,
    and verbatim FDA label excerpts so you can accurately distinguish wording variants from truly new signals.
    """
    settings, store, client = _runtime()
    result = analyze_emerging_signals(
        client,
        drug=drug,
        recent_from=recent_from,
        recent_to=recent_to,
        prior_from=prior_from,
        prior_to=prior_to,
        suspect_only=suspect_only,
        top_n=top_n,
    )
    saved = store.save_study(
        study_type="emerging_signals",
        title=f"Emerging Radar: {drug} ({recent_from[:4]} vs {prior_from[:4]}-{prior_to[:4]})",
        drug=drug,
        event_pt=None,
        filters=result["filters"],
        summary=result["totals"],
        payload=result,
    )
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True, settings=settings),
            **result,
        }
    )


@mcp.tool()
def openfda_open_dashboard(study_id: str | None = None, launch_browser: bool = True) -> str:
    """
    Ensure the Web Companion is available and return its deep-linked URL (and open the browser in local mode).
    Use when the user wants to visually inspect charts, signal stories, or head-to-head comparisons.
    """
    settings, _, _ = _runtime()
    if settings.cloud_mode or settings.public_url:
        url = _dashboard_url(settings.host, settings.port, study_id, settings=settings)
        return _to_json({"running": True, "url": url, "launched_browser": False, "cloud_mode": True})

    running = _ensure_web_server_running(settings.host, settings.port)
    url = _dashboard_url(settings.host, settings.port, study_id, settings=settings)
    if running and launch_browser:
        webbrowser.open(url)
    return _to_json(
        {
            "running": running,
            "url": url,
            "launched_browser": bool(running and launch_browser),
            "cloud_mode": False,
        }
    )


def run_mcp_server() -> None:
    """Run the PVS-Open MCP server over stdio."""
    mcp.run()
