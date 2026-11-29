"""FastAPI Web Companion & Cloud Remote MCP backend for PVS-Open."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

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
from pvs_open.config import clear_runtime_state, get_settings, mask_api_key, save_openfda_api_key
from pvs_open.mcp_installer import build_generic_mcp_config_json, inspect_mcp_clients, register_mcp_client
from pvs_open.mcp_server import mcp as mcp_server
from pvs_open.openfda_client import PUBLIC_DATA_NOTICE, OpenFDAClient, OpenFDAError, QueryFilter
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


class FilterPayload(BaseModel):
    date_from: str | None = None
    date_to: str | None = None
    serious_only: bool = False
    suspect_only: bool = False
    sex: str | None = None
    age_group: str | None = None
    country: str | None = None
    reporter_qualification: str | None = None

    def to_query_filter(self) -> QueryFilter:
        return QueryFilter(
            date_from=self.date_from,
            date_to=self.date_to,
            serious_only=self.serious_only,
            suspect_only=self.suspect_only,
            sex=self.sex,
            age_group=self.age_group,
            country=self.country,
            reporter_qualification=self.reporter_qualification,
        )


class ExploreDrugRequest(FilterPayload):
    drug: str
    top_n: int = 20


class DisproportionalityRequest(FilterPayload):
    drug: str
    event_pt: str
    stratify_by: str | None = None
    include_label_check: bool = True


class ScreenSignalsRequest(FilterPayload):
    drug: str
    top_n: int = 12
    check_labels: bool = True


class CohortRequest(FilterPayload):
    drug: str
    event_pt: str | None = None
    max_cases: int = 150


class LabelCheckRequest(BaseModel):
    drug: str
    event_pt: str


class CompareDrugsRequest(FilterPayload):
    drug_a: str
    drug_b: str
    event_pt: str
    include_label_check: bool = True


class ApiKeyUpdateRequest(BaseModel):
    api_key: str | None = None
    verify: bool = True


class EmergingSignalsRequest(BaseModel):
    drug: str
    recent_from: str = "2025-01-01"
    recent_to: str = "2025-12-31"
    prior_from: str = "2023-01-01"
    prior_to: str = "2024-12-31"
    suspect_only: bool = True
    top_n: int = 15


class CustomQueryRequest(BaseModel):
    drug: str | None = None
    drug_scope: str = "all"
    drug_role: str | None = None
    reactions: list[str] = []
    indication: str | None = None
    country: str | None = None
    reporter_qualifications: list[str] = []
    sex: str | None = None
    age_group: str | None = None
    serious_only: bool = False
    serious_outcome: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    group_by: str | None = None
    max_items: int = 100
    confirmed_broad: bool = False

    def to_spec(self) -> CustomQuerySpec:
        return CustomQuerySpec(
            drug=self.drug,
            drug_scope=self.drug_scope,
            drug_role=self.drug_role,
            reactions=self.reactions,
            indication=self.indication,
            country=self.country,
            reporter_qualifications=self.reporter_qualifications,
            sex=self.sex,
            age_group=self.age_group,
            serious_only=self.serious_only,
            serious_outcome=self.serious_outcome,
            date_from=self.date_from,
            date_to=self.date_to,
        )


def create_app() -> FastAPI:
    settings = get_settings()
    store = StudyStore(settings.db_path, cache_ttl_seconds=settings.cache_ttl_seconds)
    store.prune_cache()
    if settings.cloud_mode:
        store.prune_old_studies()
    client = OpenFDAClient(store=store, api_key=settings.openfda_api_key)

    def _base_url() -> str:
        return settings.public_url or f"http://{settings.host}:{settings.port}"

    def _study_url(study_id: str) -> str:
        return f"{_base_url()}/?study={study_id}"

    # Build stateless Streamable HTTP MCP sub-app for remote cloud AI clients (Claude.ai, ChatGPT, Gemini CLI)
    mcp_http_app: Any | None = None
    if hasattr(mcp_server, "streamable_http_app"):
        mcp_http_app = mcp_server.streamable_http_app(
            streamable_http_path="/",
            stateless_http=True,
            json_response=True,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if mcp_http_app is not None and hasattr(mcp_server, "session_manager"):
            async with mcp_server.session_manager.run():
                yield
        else:
            yield

    servers_meta = [{"url": settings.public_url}] if settings.public_url else None
    app = FastAPI(
        title="PVS-Open API & Visual Companion",
        version=__version__,
        description=(
            "Public openFDA FAERS pharmacovigilance API and Scroll Animation Visual Companion. "
            "Compatible with ChatGPT Custom GPT Actions (OpenAPI) and Remote MCP (/mcp)."
        ),
        servers=servers_meta,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(OpenFDAError)
    async def openfda_error_handler(_request: Request, exc: OpenFDAError) -> JSONResponse:
        if exc.code == "RATE_LIMITED":
            status = 429
        elif exc.code in {"API_KEY_INVALID", "BAD_REQUEST"}:
            status = 400
        else:
            status = 502
        return JSONResponse(status_code=status, content={"detail": str(exc), "code": exc.code})

    # Lightweight per-IP sliding-window rate limiter for public cloud deployments
    if settings.rate_limit_per_min > 0:
        hits: dict[str, deque[float]] = defaultdict(deque)

        @app.middleware("http")
        async def rate_limit_middleware(request: Request, call_next: Any) -> Any:
            path = request.url.path
            if path.startswith("/api/") or path.startswith("/mcp"):
                ip = (
                    (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
                    or (request.client.host if request.client else "unknown")
                )
                now = time.monotonic()
                bucket = hits[ip]
                while bucket and (now - bucket[0]) > 60.0:
                    bucket.popleft()
                if len(bucket) >= settings.rate_limit_per_min:
                    return JSONResponse(
                        status_code=429,
                        content={"detail": "Rate limit exceeded. Please wait a minute and try again."},
                    )
                bucket.append(now)
                if len(hits) > 1000:
                    stale = [k for k, q in hits.items() if not q or (now - q[-1]) > 60.0]
                    for k in stale:
                        hits.pop(k, None)
            return await call_next(request)

    if mcp_http_app is not None:
        app.mount("/mcp", mcp_http_app)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        base = _base_url()
        return {
            "app": "pvs-open",
            "status": "ok",
            "version": __version__,
            "cloud_mode": settings.cloud_mode,
            "public_url": settings.public_url,
            "mcp_endpoint": f"{base}/mcp",
            "openapi_url": f"{base}/openapi.json",
            "has_openfda_api_key": bool(settings.openfda_api_key),
            "public_data_notice": PUBLIC_DATA_NOTICE,
            "workspace": store.stats(),
        }

    @app.post("/api/cache/clear")
    def api_clear_cache() -> dict[str, Any]:
        if settings.cloud_mode:
            raise HTTPException(status_code=403, detail="Clearing cache is disabled in Cloud Mode.")
        return store.clear_all_cache(vacuum=True)

    @app.post("/api/shutdown")
    def api_shutdown() -> dict[str, Any]:
        if settings.cloud_mode:
            raise HTTPException(status_code=403, detail="Server shutdown is disabled in Cloud Mode.")

        def _exit_soon() -> None:
            time.sleep(0.35)
            clear_runtime_state(settings.data_dir, expected_pid=os.getpid())
            os._exit(0)

        threading.Thread(target=_exit_soon, daemon=True).start()
        return {"shutting_down": True}

    @app.get("/api/studies")
    def list_studies(
        limit: int = Query(50, ge=1, le=200),
        study_type: str | None = Query(None),
    ) -> dict[str, Any]:
        # In Cloud Demo Mode, keep every visitor stateless (do not expose a shared public history list)
        if settings.cloud_mode:
            return {"studies": []}
        return {"studies": store.list_studies(limit=limit, study_type=study_type)}

    @app.get("/api/studies/{study_id}")
    def get_study(study_id: str) -> dict[str, Any]:
        study = store.get_study(study_id)
        if not study:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        return study

    @app.delete("/api/studies/{study_id}")
    def delete_study(study_id: str) -> dict[str, Any]:
        if settings.cloud_mode:
            raise HTTPException(status_code=403, detail="Deleting studies is disabled in Cloud Demo Mode.")
        deleted = store.delete_study(study_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        return {"deleted": True, "id": study_id}

    @app.get("/api/studies/{study_id}/export")
    def export_study(
        study_id: str,
        fmt: str = Query("html", pattern="^(html|csv|json|markdown)$"),
    ) -> Any:
        study = store.get_study(study_id)
        if not study:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        if fmt == "html":
            content = export_study_to_snapshot_html(study)
            return HTMLResponse(
                content,
                headers={"Content-Disposition": f'attachment; filename="{study_id}-snapshot.html"'},
            )
        cloud_export_cap = 5000 if settings.cloud_mode else None
        if fmt == "json":
            if study.get("study_type") == "custom_query":
                return StreamingResponse(
                    stream_custom_query_json(client, study, max_records=cloud_export_cap),
                    media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{study_id}.json"'},
                )
            content = export_study_to_json(study)
            return PlainTextResponse(
                content,
                media_type="application/json; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{study_id}.json"'},
            )
        if fmt == "markdown":
            content = export_study_to_markdown(study)
            return PlainTextResponse(
                content,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{study_id}.md"'},
            )
        if study.get("study_type") == "custom_query":
            return StreamingResponse(
                stream_custom_query_csv(client, study, max_records=cloud_export_cap),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{study_id}.csv"'},
            )
        content = export_study_to_csv(study)
        return PlainTextResponse(
            content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{study_id}.csv"'},
        )

    @app.post("/api/studies/{study_id}/rerun-diff")
    def api_rerun_diff(study_id: str) -> dict[str, Any]:
        baseline = store.get_study(study_id)
        if not baseline:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        try:
            diff_payload = rerun_and_diff_study(client, baseline)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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
        return {**saved, "payload": diff_payload}

    @app.get("/api/mcp/status")
    def api_mcp_status() -> dict[str, Any]:
        if settings.cloud_mode:
            return {
                "clients": [],
                "frozen": settings.frozen,
                "cloud_mode": True,
                "mcp_endpoint": f"{_base_url()}/mcp",
                "config_json": None,
            }
        return {
            "clients": inspect_mcp_clients(),
            "frozen": settings.frozen,
            "cloud_mode": False,
            "mcp_endpoint": f"{_base_url()}/mcp",
            "config_json": build_generic_mcp_config_json(),
        }

    @app.post("/api/mcp/register")
    def api_mcp_register(client_name: str = Query("antigravity", alias="client")) -> dict[str, Any]:
        if settings.cloud_mode:
            raise HTTPException(status_code=403, detail="Local MCP file registration is disabled in Cloud Mode.")
        try:
            return register_mcp_client(client_name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/settings")
    def api_get_settings() -> dict[str, Any]:
        live = get_settings()
        return {
            "cloud_mode": live.cloud_mode,
            "mcp_endpoint": f"{_base_url()}/mcp",
            "openapi_url": f"{_base_url()}/openapi.json",
            "chatgpt_gpt_url": live.chatgpt_gpt_url,
            "has_openfda_api_key": bool(live.openfda_api_key),
            "masked_key": None if live.cloud_mode else mask_api_key(live.openfda_api_key),
            "data_dir": None if live.cloud_mode else str(live.data_dir),
        }

    @app.post("/api/settings/api-key")
    def api_set_api_key(req: ApiKeyUpdateRequest) -> dict[str, Any]:
        if settings.cloud_mode:
            raise HTTPException(status_code=403, detail="API key is managed by server environment variables in Cloud Mode.")
        cleaned = (req.api_key or "").strip()
        verification: dict[str, Any] | None = None
        if cleaned and req.verify:
            verification = client.verify_api_key(cleaned)
            if verification.get("valid") is False:
                raise HTTPException(status_code=400, detail=verification["message"])
        res = save_openfda_api_key(settings.data_dir, cleaned or None)
        live = get_settings()
        client.api_key = live.openfda_api_key
        return {
            **res,
            "verified": verification.get("valid") if verification else None,
            "message": verification.get("message") if verification else None,
        }

    @app.post("/api/explore/drug")
    def api_explore_drug(req: ExploreDrugRequest) -> dict[str, Any]:
        qf = req.to_query_filter()
        result = explore_drug(client, req.drug, qf=qf, top_n=req.top_n)
        saved = store.save_study(
            study_type="drug_exploration",
            title=f"Drug Profile: {req.drug}",
            drug=req.drug,
            event_pt=None,
            filters=qf.to_dict(),
            summary=result["totals"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/explore/event")
    def api_explore_event(
        event_pt: str = Query(...),
        top_n: int = Query(20, ge=5, le=50),
    ) -> dict[str, Any]:
        result = explore_event(client, event_pt, top_n=top_n)
        saved = store.save_study(
            study_type="event_exploration",
            title=f"Event Profile: {event_pt}",
            drug=None,
            event_pt=event_pt,
            filters={},
            summary=result["totals"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/disproportionality")
    def api_disproportionality(req: DisproportionalityRequest) -> dict[str, Any]:
        qf = req.to_query_filter()
        result = run_disproportionality(
            client,
            drug=req.drug,
            event_pt=req.event_pt,
            qf=qf,
            stratify_by=req.stratify_by,
            include_label_check=req.include_label_check,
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
            title=f"2x2 Signal: {req.drug} -> {req.event_pt}",
            drug=req.drug,
            event_pt=req.event_pt,
            filters=qf.to_dict(),
            summary=summary,
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/screen-signals")
    def api_screen_signals(req: ScreenSignalsRequest) -> dict[str, Any]:
        qf = req.to_query_filter()
        result = screen_drug_signals(
            client,
            drug=req.drug,
            qf=qf,
            top_n=req.top_n,
            check_labels=req.check_labels,
        )
        saved = store.save_study(
            study_type="signal_screening",
            title=f"Signal Screening: {req.drug} (Top {req.top_n})",
            drug=req.drug,
            event_pt=None,
            filters=qf.to_dict(),
            summary=result["totals"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/label-check")
    def api_label_check(req: LabelCheckRequest) -> dict[str, Any]:
        return check_drug_label(client, req.drug, req.event_pt)

    @app.post("/api/compare-drugs")
    def api_compare_drugs(req: CompareDrugsRequest) -> dict[str, Any]:
        qf = req.to_query_filter()
        result = compare_drugs(
            client,
            drug_a=req.drug_a,
            drug_b=req.drug_b,
            event_pt=req.event_pt,
            qf=qf,
            include_label_check=req.include_label_check,
        )
        saved = store.save_study(
            study_type="drug_comparison",
            title=f"{req.drug_a} vs {req.drug_b} -> {req.event_pt}",
            drug=f"{req.drug_a} vs {req.drug_b}",
            event_pt=req.event_pt,
            filters=qf.to_dict(),
            summary=result["comparison"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/emerging-signals")
    def api_emerging_signals(req: EmergingSignalsRequest) -> dict[str, Any]:
        result = analyze_emerging_signals(
            client,
            drug=req.drug,
            recent_from=req.recent_from,
            recent_to=req.recent_to,
            prior_from=req.prior_from,
            prior_to=req.prior_to,
            suspect_only=req.suspect_only,
            top_n=req.top_n,
        )
        saved = store.save_study(
            study_type="emerging_signals",
            title=f"Emerging Radar: {req.drug} ({req.recent_from[:4]} vs {req.prior_from[:4]}-{req.prior_to[:4]})",
            drug=req.drug,
            event_pt=None,
            filters=result["filters"],
            summary=result["totals"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/cohort")
    def api_cohort(req: CohortRequest) -> dict[str, Any]:
        qf = req.to_query_filter()
        result = analyze_cohort(
            client,
            drug=req.drug,
            event_pt=req.event_pt,
            qf=qf,
            max_cases=req.max_cases,
        )
        summary = {
            "total_matching_openfda": result["deduplication"]["total_matching_openfda"],
            "unique_cases_analyzed": result["deduplication"]["unique_cases_analyzed"],
            "median_tto_days": result["time_to_onset"]["median_days"],
            "median_age_years": result["demographics"]["median_age_years"],
        }
        label = f"{req.drug} -> {req.event_pt}" if req.event_pt else req.drug
        saved = store.save_study(
            study_type="cohort_analysis",
            title=f"Cohort Analysis: {label}",
            drug=req.drug,
            event_pt=req.event_pt,
            filters=qf.to_dict(),
            summary=summary,
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    @app.post("/api/query/preflight")
    def api_query_preflight(req: CustomQueryRequest) -> dict[str, Any]:
        return preflight_query(client, req.to_spec(), group_by=req.group_by)

    @app.post("/api/query/run")
    def api_query_run(req: CustomQueryRequest) -> dict[str, Any]:
        try:
            result = run_custom_query(
                client,
                req.to_spec(),
                group_by=req.group_by,
                max_items=req.max_items,
                confirmed_broad=req.confirmed_broad,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if result.get("status") == "blocked_too_broad":
            return result
        title_bits = [b for b in [req.drug, ", ".join(req.reactions[:2]) if req.reactions else None, req.group_by] if b]
        title = "Custom Query: " + (" · ".join(title_bits) if title_bits else "FAERS Slice")
        saved = store.save_study(
            study_type="custom_query",
            title=title,
            drug=req.drug,
            event_pt=", ".join(req.reactions) if req.reactions else None,
            filters=result["query_spec"],
            summary=result["totals"],
            payload=result,
        )
        return {**saved, "dashboard_url": _study_url(saved["id"]), "payload": result}

    # Serve built React SPA if available
    static_dir = settings.static_dir
    assets_dir = static_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> Any:
        index_html = static_dir / "index.html"
        if index_html.is_file():
            return FileResponse(str(index_html))
        return PlainTextResponse(
            "PVS-Open frontend is not built yet. Run `npm install && npm run build` inside `frontend/`.",
            status_code=200,
        )

    return app


app = create_app()
