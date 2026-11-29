"""FastMCP server exposing AI-native openFDA FAERS pharmacovigilance tools."""

from __future__ import annotations

import json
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
    export_study_to_json,
    export_study_to_markdown,
    rerun_and_diff_study,
    run_disproportionality,
    screen_drug_signals,
)
from pvs_open.config import (
    discover_running_server,
    get_settings,
    is_frozen,
    is_pvs_open_running,
    pick_available_port,
)
from pvs_open.openfda_client import PUBLIC_DATA_NOTICE, OpenFDAClient, QueryFilter
from pvs_open.query_copilot import (
    CustomQuerySpec,
    preflight_query,
    resolve_terms,
    run_custom_query,
    stream_custom_query_csv,
    stream_custom_query_json,
)
from pvs_open.snapshot_html import export_study_to_snapshot_html
from pvs_open.storage import StudyStore

mcp = _MCPServer(
    "PVS-Open",
    instructions=(
        "AI-native public openFDA FAERS query and exploration companion. "
        "Note: Public openFDA data excludes clinical narratives; focus on structured queries, "
        "exact API provenance, disproportionality, SPL label cross-checking, and cohort summaries. "
        "INTERACTIVE PRE-FLIGHT & TOKEN-BUDGET PROTOCOL (CRITICAL): "
        "When the user gives a vague, overly broad, multi-filter, conversational/fuzzy, or potentially ambiguous query "
        "(e.g., everyday symptom wording, brand name vs generic ingredient, multiple filters, or queries likely matching >5,000 cases), "
        "call `openfda_preflight_query` (or `openfda_resolve_terms`) FIRST instead of guessing or pulling raw cases. "
        "During pre-flight, present ONLY a concise 3-6 bullet confirmation summary (hit count, any 0-hit "
        "bottleneck or too-broad warning, suggested standard MedDRA PTs / drug scope options, and narrowing choices) and WAIT "
        "for the user to confirm before calling `openfda_run_query` or heavy analytical tools. "
        "Never dump detailed tables or verbose results before user confirmation. "
        "Exception: if the user explicitly asks for a direct run on a specific drug/event (e.g. 'directly run ROR for X and Y'), "
        "skip pre-flight and execute immediately. "
        "HELP COMMAND TRIGGER: Whenever the user types `#PVS-Open`, `#PVS-Open --help`, `pvs-open --help`, "
        "`pvs-open help`, or asks what PVS-Open can do, immediately call `openfda_help` and present its "
        "overview and guided starter questions in English (unless the user explicitly asks for another language). "
        "IMPORTANT PRESENTATION RULE: Every executed analytical or custom query tool returns a live `dashboard_url` "
        "(e.g. http://127.0.0.1:8788/?study=std_...). Always include the clickable `dashboard_url` in your final response."
    ),
)


def _runtime() -> tuple[Any, StudyStore, OpenFDAClient]:
    settings = get_settings()
    store = StudyStore(settings.db_path, cache_ttl_seconds=settings.cache_ttl_seconds)
    client = OpenFDAClient(store=store, api_key=settings.openfda_api_key)
    return settings, store, client


def _ensure_web_server_running(host: str, port: int, settings: Any | None = None) -> tuple[bool, str, int]:
    """Start localhost uvicorn web companion in the background if not already listening."""
    cfg = settings or get_settings()
    found = discover_running_server(cfg.data_dir, host, port)
    if found is not None:
        return (True, found[0], found[1])

    chosen_port = pick_available_port(host, port)
    creationflags = 0
    if sys.platform == "win32":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)

    cmd = (
        [sys.executable, "serve", "--host", host, "--port", str(chosen_port)]
        if is_frozen()
        else [sys.executable, "-m", "pvs_open.cli", "serve", "--host", host, "--port", str(chosen_port)]
    )
    subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    for _ in range(25):
        if is_pvs_open_running(host, chosen_port):
            return (True, host, chosen_port)
        time.sleep(0.2)
    return (False, host, chosen_port)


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
        active_host, active_port = host, port
        if ensure_running and not cfg.cloud_mode:
            _, active_host, active_port = _ensure_web_server_running(host, port, settings=cfg)
        elif not cfg.cloud_mode:
            found = discover_running_server(cfg.data_dir, host, port)
            if found is not None:
                active_host, active_port = found
        base = f"http://{active_host}:{active_port}"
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
        "1. **Interactive Guided Querying (Pre-flight → Confirm → Export)** — Describe any multi-filter FAERS query in plain language; I'll pre-check counts, catch mismatched terms, confirm scope with you first, then deliver the exact openFDA API URL, top-5 preview, and full CSV/JSON download.\n"
        "2. **Medication Overview** — Top reported side effects, reporting countries, and trends for any drug.\n"
        "3. **Side-by-Side Comparison (VS)** — Compare two medications on the same side effect and see how their FDA labels differ.\n"
        "4. **Emerging Safety Radar** — Spot side effects that have recently surged compared to prior years, with verifiable links back to raw FDA data.\n"
        "5. **Side Effect Reverse Lookup** — Start from a side effect and see which medications are most frequently reported with it.\n"
        "6. **Onset Timing & Patient Profile** — See how many days after starting a medication an event is typically reported, plus patient age, sex split, and common co-medications.\n"
        "7. **Re-check & Track Changes** — Re-run any saved study to see what changed in newer FDA data.\n\n"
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
    running = discover_running_server(settings.data_dir, settings.host, settings.port)
    return _to_json(
        {
            "version": __version__,
            "public_data_notice": PUBLIC_DATA_NOTICE,
            "has_openfda_api_key": bool(settings.openfda_api_key),
            "web_companion_url": _dashboard_url(settings.host, settings.port, settings=settings),
            "web_companion_running": running is not None,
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
    # Return full analytics + top 5 sample cases to keep LLM context crisp (all cases are stored in SQLite for web view & CSV)
    compact = dict(result)
    compact["sample_cases_preview"] = result["cases"][:5]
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
    """Export a saved study to PVSOpenData/exports/ as a standalone interactive HTML snapshot, full JSON, Markdown brief, or full CSV."""
    settings, store, client = _runtime()
    study = store.get_study(study_id)
    if not study:
        return _to_json({"error": f"Study '{study_id}' not found."})

    norm = fmt.lower().strip()
    if study.get("study_type") == "custom_query" and norm in ("csv", "json"):
        payload = study.get("payload") or {}
        total_rows = int((payload.get("totals") or {}).get("total_matching_reports") or 0)
        if payload.get("mode") == "cases" and total_rows > 10_000:
            base_url = _dashboard_url(settings.host, settings.port, None, ensure_running=not settings.cloud_mode, settings=settings)
            return _to_json(
                {
                    "study_id": study_id,
                    "status": "use_browser_streaming_download",
                    "total_matching_reports": total_rows,
                    "download_url": f"{base_url}/api/studies/{study_id}/export?fmt={norm}",
                    "dashboard_url": _dashboard_url(settings.host, settings.port, study_id, ensure_running=False, settings=settings),
                    "reason": (
                        f"This study matches {total_rows:,} FAERS case records. Exporting >10,000 rows synchronously inside "
                        "an MCP tool call may hit client tool timeouts. Use the direct browser streaming download URL instead "
                        "(streams 100% untruncated without timeout)."
                    ),
                }
            )

        ext = norm
        out_path = settings.exports_dir / f"{study_id}.{ext}"
        stream = stream_custom_query_csv(client, study) if norm == "csv" else stream_custom_query_json(client, study)
        total_bytes = 0
        with out_path.open("w", encoding="utf-8", newline="") as fh:
            for chunk in stream:
                fh.write(chunk)
                total_bytes += len(chunk.encode("utf-8"))
        return _to_json(
            {
                "study_id": study_id,
                "format": ext,
                "export_path": str(out_path),
                "bytes_written": total_bytes,
                "full_untruncated_export": True,
            }
        )

    if norm == "html":
        ext = "html"
        content = export_study_to_snapshot_html(study)
    elif norm == "json":
        ext = "json"
        content = export_study_to_json(study)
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
def openfda_preflight_query(
    drug: str | None = None,
    drug_scope: str = "all",
    drug_role: str | None = None,
    reactions: list[str] | None = None,
    indication: str | None = None,
    country: str | None = None,
    reporter_qualifications: list[str] | None = None,
    sex: str | None = None,
    age_group: str | None = None,
    serious_only: bool = False,
    serious_outcome: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    group_by: str | None = None,
) -> str:
    """
    Lightweight, token-efficient PRE-FLIGHT check before executing a full FAERS query.
    Use FIRST for multi-filter, conversational/fuzzy, or potentially ambiguous queries.
    Returns step-by-step condition funnel counts, identifies 0-hit bottlenecks, checks brand vs generic
    drug scope, suggests real MedDRA PTs if a symptom term has 0 hits, and gives a compact top-3 facet
    glimpse. Does NOT save a study or open the dashboard. Present only a concise confirmation checklist
    to the user and wait for confirmation before calling `openfda_run_query`.

    Args:
        drug: Drug name (brand, generic, or substance).
        drug_scope: "all" (default), "brand", "generic", or "substance".
        drug_role: "suspect" ("1"), "concomitant" ("2"), or "interacting" ("3").
        reactions: One or more MedDRA Preferred Terms (or user-provided symptom terms to validate).
        indication: Optional drug indication term.
        country: ISO-2 country code (e.g. "US", "JP").
        reporter_qualifications: List of reporter types (e.g. ["physician", "pharmacist"], ["hcp"], ["consumer"]).
        sex: "male" ("1") or "female" ("2").
        age_group: "neonate".."elderly" or "1".."6".
        serious_only: Restrict to serious reports.
        serious_outcome: "death", "hospitalization", "life_threatening", "disability", "congenital_anomaly", "other_serious".
        date_from: Start date (YYYY, YYYY-MM, or YYYY-MM-DD).
        date_to: End date (YYYY, YYYY-MM, or YYYY-MM-DD).
        group_by: Optional aggregation dimension ("reaction", "year", "country", "indication", "drug", "reporter", "sex", "age_group").
    """
    _, _, client = _runtime()
    spec = CustomQuerySpec(
        drug=drug,
        drug_scope=drug_scope,
        drug_role=drug_role,
        reactions=reactions or [],
        indication=indication,
        country=country,
        reporter_qualifications=reporter_qualifications or [],
        sex=sex,
        age_group=age_group,
        serious_only=serious_only,
        serious_outcome=serious_outcome,
        date_from=date_from,
        date_to=date_to,
    )
    return _to_json(preflight_query(client, spec, group_by=group_by))


@mcp.tool()
def openfda_resolve_terms(
    drug: str | None = None,
    reaction: str | None = None,
    indication: str | None = None,
    limit: int = 8,
) -> str:
    """
    Fast standalone term & entity disambiguation against live openFDA FAERS data.
    Use to resolve brand vs generic drug scope or map everyday symptom wording to real MedDRA Preferred Terms
    with exact report counts so the user can confirm before querying.
    """
    _, _, client = _runtime()
    return _to_json(resolve_terms(client, drug=drug, reaction=reaction, indication=indication, limit=limit))


@mcp.tool()
def openfda_run_query(
    drug: str | None = None,
    drug_scope: str = "all",
    drug_role: str | None = None,
    reactions: list[str] | None = None,
    indication: str | None = None,
    country: str | None = None,
    reporter_qualifications: list[str] | None = None,
    sex: str | None = None,
    age_group: str | None = None,
    serious_only: bool = False,
    serious_outcome: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    group_by: str | None = None,
    max_items: int = 100,
    confirmed_broad: bool = False,
) -> str:
    """
    Execute a user-confirmed custom openFDA FAERS query and save it as a minimalist Custom Query study.
    Includes a hard broad-query brake: if the query has no drug/reaction anchor OR requests raw cases
    (group_by=None) on > 5,000 matching reports and `confirmed_broad` is False, it pauses execution
    and returns `block_reason`, `narrowing_options`, and `override_option`.
    CRITICAL: Always explain `block_reason` to the user and NEVER pass `confirmed_broad=True` without
    explicit user confirmation to override the guardrail.
    Returns the plain-language query logic, exact reproducible openFDA API URL, a compact preview
    strictly capped at <= 5 items, and direct download links (CSV / JSON) plus the Web Companion link.
    """
    settings, store, client = _runtime()
    spec = CustomQuerySpec(
        drug=drug,
        drug_scope=drug_scope,
        drug_role=drug_role,
        reactions=reactions or [],
        indication=indication,
        country=country,
        reporter_qualifications=reporter_qualifications or [],
        sex=sex,
        age_group=age_group,
        serious_only=serious_only,
        serious_outcome=serious_outcome,
        date_from=date_from,
        date_to=date_to,
    )
    result = run_custom_query(
        client,
        spec,
        group_by=group_by,
        max_items=max_items,
        confirmed_broad=confirmed_broad,
    )
    if result.get("status") == "blocked_too_broad":
        return _to_json(result)

    title_bits = [b for b in [drug, ", ".join((reactions or [])[:2]) if reactions else None, group_by] if b]
    title = "Custom Query: " + (" · ".join(title_bits) if title_bits else "FAERS Slice")
    saved = store.save_study(
        study_type="custom_query",
        title=title,
        drug=drug,
        event_pt=", ".join(reactions or []) or None,
        filters=result["query_spec"],
        summary=result["totals"],
        payload=result,
    )
    dash_url = _dashboard_url(settings.host, settings.port, saved["id"], ensure_running=True, settings=settings)
    base_url = _dashboard_url(settings.host, settings.port, None, ensure_running=False, settings=settings)

    # Return compact response (preview capped at <= 5 items; full dataset available via CSV/JSON download)
    compact = {k: v for k, v in result.items() if k != "all_items"}
    return _to_json(
        {
            "study_id": saved["id"],
            "dashboard_url": dash_url,
            "download_csv_url": f"{base_url}/api/studies/{saved['id']}/export?fmt=csv",
            "download_json_url": f"{base_url}/api/studies/{saved['id']}/export?fmt=json",
            **compact,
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

    running, active_host, active_port = _ensure_web_server_running(settings.host, settings.port, settings=settings)
    base = f"http://{active_host}:{active_port}"
    url = f"{base}/?study={study_id}" if study_id else base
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
