"""FastAPI localhost Web Companion backend for PVS-Open."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pvs_open import __version__
from pvs_open.analytics import (
    analyze_cohort,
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
from pvs_open.config import get_settings, mask_api_key, save_openfda_api_key
from pvs_open.mcp_installer import inspect_mcp_clients, register_mcp_client
from pvs_open.openfda_client import PUBLIC_DATA_NOTICE, OpenFDAClient, QueryFilter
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


def create_app() -> FastAPI:
    settings = get_settings()
    store = StudyStore(settings.db_path, cache_ttl_seconds=settings.cache_ttl_seconds)
    client = OpenFDAClient(store=store, api_key=settings.openfda_api_key)

    app = FastAPI(
        title="PVS-Open Web Companion",
        version=__version__,
        description="Lightweight localhost visual microscope for AI-native openFDA FAERS surveillance.",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "has_openfda_api_key": bool(settings.openfda_api_key),
            "public_data_notice": PUBLIC_DATA_NOTICE,
            "workspace": store.stats(),
        }

    @app.get("/api/studies")
    def list_studies(
        limit: int = Query(50, ge=1, le=200),
        study_type: str | None = Query(None),
    ) -> dict[str, Any]:
        return {"studies": store.list_studies(limit=limit, study_type=study_type)}

    @app.get("/api/studies/{study_id}")
    def get_study(study_id: str) -> dict[str, Any]:
        study = store.get_study(study_id)
        if not study:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        return study

    @app.delete("/api/studies/{study_id}")
    def delete_study(study_id: str) -> dict[str, Any]:
        deleted = store.delete_study(study_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Study '{study_id}' not found.")
        return {"deleted": True, "id": study_id}

    @app.get("/api/studies/{study_id}/export")
    def export_study(
        study_id: str,
        fmt: str = Query("html", pattern="^(html|csv|markdown)$"),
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
        if fmt == "markdown":
            content = export_study_to_markdown(study)
            return PlainTextResponse(
                content,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{study_id}.md"'},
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
        return {"clients": inspect_mcp_clients(), "frozen": settings.frozen}

    @app.post("/api/mcp/register")
    def api_mcp_register(client_name: str = Query("antigravity", alias="client")) -> dict[str, Any]:
        try:
            return register_mcp_client(client_name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/settings")
    def api_get_settings() -> dict[str, Any]:
        live = get_settings()
        return {
            "has_openfda_api_key": bool(live.openfda_api_key),
            "masked_key": mask_api_key(live.openfda_api_key),
            "data_dir": str(live.data_dir),
        }

    @app.post("/api/settings/api-key")
    def api_set_api_key(req: ApiKeyUpdateRequest) -> dict[str, Any]:
        res = save_openfda_api_key(settings.data_dir, req.api_key)
        live = get_settings()
        client.api_key = live.openfda_api_key
        return res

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
        return {**saved, "payload": result}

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
        return {**saved, "payload": result}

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
        return {**saved, "payload": result}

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
        return {**saved, "payload": result}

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
        return {**saved, "payload": result}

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
        return {**saved, "payload": result}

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
