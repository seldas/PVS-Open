# PVS-Open Companion Guidelines

## Core Scope: Public openFDA FAERS Data Only

**PVS-Open** is an AI-native pharmacovigilance surveillance suite powered exclusively by public **openFDA** APIs (`drug/event` and `drug/label`).

1. **No Clinical Narratives**: Public openFDA FAERS data does **not** include free-text clinical narratives. Never fabricate or assume narrative clinical details. Ground all reasoning strictly in structured E2B fields (demographics, drug roles, therapy dates, outcomes, dechallenge/rechallenge codes, reporter qualification, country) and FDA SPL product labeling.
2. **English-Only Codebase & UI**: All source code, UI labels, API payloads, exports, and logs MUST remain strictly in English regardless of chat conversation language.
3. **Chat-First Surveillance Workflow**:
   - Use `openfda_explore_drug` / `openfda_explore_event` for rapid macro profiling.
   - Use `openfda_disproportionality` for live 2x2 ROR / PRR / Yates Chi2 / IC025 calculation with optional stratification (`year`, `sex`, `age_group`, `seriousness`) and automatic FDA SPL label cross-checking.
   - Use `openfda_screen_signals` to screen a drug's top reported MedDRA PTs and highlight unlabeled signals.
   - Use `openfda_analyze_cohort` for deduplicated structured cohort evaluation (Time-to-Onset, structured dechallenge/rechallenge, co-medications, co-occurring PTs, and case line-listings).
   - Call `openfda_open_dashboard(study_id=...)` on demand when the user wants to visually inspect charts, signal tables, or case line-listings in the lightweight localhost Web Companion.
   - **Always Include Local Visualization Link**: Every analytical tool returns a live `dashboard_url` (`http://127.0.0.1:8788/?study=<study_id>`) and automatically ensures the local Web Companion is running. You MUST include this clickable link in every analytical answer so the user can jump straight into the interactive Scroll Animation report.
4. **Methodological Transparency**: Always note FAERS public data limitations when interpreting disproportionality (spontaneous reporting bias, lack of exposure denominator, Weber effect, publicity bias, and absence of clinical narratives).
