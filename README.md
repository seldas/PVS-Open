# PVS-Open: AI-Native openFDA FAERS Public Explorer

**PVS-Open** is a lightweight, AI-native pharmacovigilance explorer powered exclusively by public **openFDA** APIs (`drug/event` and `drug/label`). It pairs a **13-tool Model Context Protocol (MCP)** server for desktop AI companions (**Antigravity**, **Claude Desktop**, **Cursor**) with an airy, light-mode **Scroll Animation Web Companion** (`http://127.0.0.1:8788`) and **single-file offline HTML snapshots**.

> **Public Data Notice (Not Medical Advice)**: Public openFDA FAERS reports are spontaneous, exclude clinical narratives, cannot establish drug-event causation, and do not measure true incidence rates. For specialist regulatory pharmacovigilance (internal narratives, 29-sheet DASR workbooks, NER, forensic deduplication, and 21 CFR Part 11 audit trails), use [**PVS**](https://github.com/seldas/PVS).

---

## What PVS-Open Can Do

1. **Real-Time Multi-Dimensional FAERS Exploration (`openfda_explore_drug` / `openfda_explore_event`)**
   - Instant database-wide openFDA `count=` aggregations across 21M+ public reports: total/serious/hospitalization/fatal counts, top MedDRA Preferred Terms (PTs), annual reporting trends, demographics, country footprint, and reporter qualifications.
2. **Live 2×2 Disproportionality Engine (`openfda_disproportionality` / `openfda_screen_signals`)**
   - Real-time database-wide 2×2 contingency calculation (**ROR with 95% CI**, **PRR with 95% CI**, **Yates-corrected $\chi^2$**, and **WHO-UMC BCPNN IC / IC025**).
   - Optional stratification (`sex`, `age_group`, `year`, `seriousness`) and batch screening of a drug's top MedDRA PTs.
3. **Head-to-Head Drug Comparison (`openfda_compare_drugs`)**
   - Side-by-side comparison of two drugs on the same MedDRA PT under identical filters (relative ROR multiplier, matched report counts, IC025, and FDA label comparison) rendered in a dedicated **VS Scroll Story** with dual breathing SVG gauges.
4. **Automatic FDA SPL Label Cross-Check (`openfda_check_label`)**
   - Queries openFDA `drug/label` to inspect **Boxed Warnings**, **Contraindications**, **Warnings & Precautions**, and **Adverse Reactions** with UK↔US spelling compatibility (`diarrhoea` ↔ `diarrhea`, `haemorrhage` ↔ `hemorrhage`).
5. **Structured Cohort & Time-to-Onset Analytics (`openfda_analyze_cohort`)**
   - Fetches structured ICSRs, deduplicates by `safetyreportid` (retaining highest `safetyreportversion`) with structural fingerprint checks, computes **Time-to-Onset (TTO)** median/IQR/buckets, and tallies structured **Dechallenge (`actiondrug`)** and **Rechallenge (`drugrecurreadministration`)** codes.
6. **Longitudinal Re-run & Temporal Diff (`openfda_rerun_diff`)**
   - Re-executes any saved disproportionality or drug-profile study against live openFDA (bypassing cache) to track `ΔReports`, `ΔROR`, `ΔIC025`, and FDA label status changes over time.
7. **Scroll-Animated Light Web Companion & Offline HTML Snapshots (`openfda_export_study`)**
   - Keynote-style 3D full-screen deck transitions (mouse wheel, keyboard arrows, touch swipe) with breathing SVG signal rings, one-glance layouts, and 1-click export to **standalone offline `.html` snapshots**, **Markdown briefs**, or **CSV**.
   - Local SQLite WAL vault (`%LOCALAPPDATA%\PVS-Open\data\pvs_open.db`) shared seamlessly between MCP calls and the Web Companion.

---

## Quickstart (Zero-Dependency Windows Release)

No Python, Node.js, Git, or Administrator (UAC) rights required:

1. Download **`PVS-Open-0.1.0-win64-portable.zip`** (or `PVS-Open-Setup-0.1.0.exe`) from [GitHub Releases](https://github.com/seldas/PVS-Open/releases).
2. Double-click **`PVS-Open.exe`** — it automatically starts the local Web Companion and opens your browser.
3. Click **`✦ Explore / Connect`** in the top-right corner and choose **Antigravity**, **Claude**, or **Cursor** for 1-click MCP registration.

---

## Run from Source (Developers)

```powershell
# 1. Create virtual environment & install backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"

# 2. Build the lightweight React frontend
cd frontend
npm install
npm run build
cd ..

# 3. Register MCP server (antigravity | claude | cursor)
.\.venv\Scripts\python.exe scripts\register_mcp.py --client antigravity

# 4. Run tests
.\.venv\Scripts\python.exe -m pytest -v

# 5. Start Web Companion
.\.venv\Scripts\python.exe -m pvs_open.cli serve

# 6. Build standalone PVS-Open.exe & portable release ZIP
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

## Optional openFDA API Key

Copy `.env.example` to `.env` and set `OPENFDA_API_KEY` (free from [open.fda.gov](https://open.fda.gov/apis/authentication/)) to raise the daily quota from 1,000 to 120,000 requests/day.

## MCP Tools Reference (13 Tools)

| Tool | Purpose |
|---|---|
| `openfda_workspace_status` | Workspace DB stats, API key status, and recent studies |
| `openfda_explore_drug` | Macro drug profile (totals, top PTs, annual trend, countries, reporters) |
| `openfda_explore_event` | Macro adverse event profile (top associated drugs, trends, countries) |
| `openfda_disproportionality` | Live 2×2 ROR / PRR / Yates $\chi^2$ / IC025 + stratification + SPL label check |
| `openfda_screen_signals` | Batch screening of a drug's top MedDRA PTs with label status |
| `openfda_compare_drugs` | Head-to-head VS comparison of two drugs on the same MedDRA PT |
| `openfda_check_label` | Direct FDA SPL product label text lookup |
| `openfda_analyze_cohort` | Deduplicated structured cohort, TTO distribution, dechallenge/rechallenge |
| `openfda_rerun_diff` | Longitudinal re-run & temporal diff against a saved baseline study |
| `openfda_list_studies` | List saved studies with clickable local dashboard links |
| `openfda_get_study` | Fetch a full saved study by `study_id` |
| `openfda_export_study` | Export standalone `.html` snapshot, `.md` brief, or `.csv` |
| `openfda_open_dashboard` | Ensure localhost Web Companion is running and return/open deep link |
