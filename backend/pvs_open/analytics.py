"""Clinical pharmacovigilance analytics engine for public openFDA FAERS data."""

from __future__ import annotations

import csv
import io
import math
import re
from collections import Counter
from datetime import datetime
from typing import Any

from pvs_open.openfda_client import (
    ACTION_DRUG_MAP,
    AGE_GROUP_MAP,
    DRUG_ROLE_MAP,
    OUTCOME_MAP,
    PUBLIC_DATA_NOTICE,
    QUALIFICATION_MAP,
    RECHALLENGE_MAP,
    SEX_MAP,
    OpenFDAClient,
    QueryFilter,
    build_drug_clause,
    build_event_clause,
    build_filter_clauses,
    combine_clauses,
)


def _round(val: float | None, digits: int = 3) -> float | None:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(val, digits)


def compute_2x2_metrics(a: int, drug_total: int, event_total: int, grand_total: int) -> dict[str, Any]:
    """
    Compute standard pharmacovigilance disproportionality statistics from 2x2 counts.

    Contingency table:
        a = drug AND event
        b = drug AND NOT event  (drug_total - a)
        c = NOT drug AND event  (event_total - a)
        d = NOT drug AND NOT event (grand_total - a - b - c)
    """
    a = max(0, int(a))
    b = max(0, int(drug_total) - a)
    c = max(0, int(event_total) - a)
    d = max(0, int(grand_total) - a - b - c)
    n = a + b + c + d

    expected = ((a + b) * (a + c) / n) if n > 0 else 0.0

    # ROR & 95% CI
    ror: float | None = None
    ror_ci_low: float | None = None
    ror_ci_high: float | None = None
    if a > 0 and b > 0 and c > 0 and d > 0:
        ror = (a * d) / (b * c)
        se_ln_ror = math.sqrt((1 / a) + (1 / b) + (1 / c) + (1 / d))
        ror_ci_low = math.exp(math.log(ror) - 1.96 * se_ln_ror)
        ror_ci_high = math.exp(math.log(ror) + 1.96 * se_ln_ror)

    # PRR & 95% CI
    prr: float | None = None
    prr_ci_low: float | None = None
    prr_ci_high: float | None = None
    if a > 0 and (a + b) > 0 and c > 0 and (c + d) > 0:
        p1 = a / (a + b)
        p0 = c / (c + d)
        prr = p1 / p0
        se_ln_prr = math.sqrt((1 / a) - (1 / (a + b)) + (1 / c) - (1 / (c + d)))
        prr_ci_low = math.exp(math.log(prr) - 1.96 * se_ln_prr)
        prr_ci_high = math.exp(math.log(prr) + 1.96 * se_ln_prr)

    # Yates-corrected Chi-square
    chi2: float | None = None
    denom = (a + b) * (c + d) * (a + c) * (b + d)
    if n > 0 and denom > 0:
        num = max(0.0, abs(a * d - b * c) - (n / 2.0))
        chi2 = (n * (num ** 2)) / denom

    # WHO-UMC BCPNN Information Component (Norén et al. shrinkage formula)
    ic: float | None = None
    ic025: float | None = None
    if n > 0:
        ic = math.log2((a + 0.5) / (expected + 0.5))
        ic025 = ic - 3.3 * ((a + 0.5) ** -0.5) - 2.0 * ((a + 0.5) ** -1.5)

    ror_signal = bool(a >= 3 and ror_ci_low is not None and ror_ci_low > 1.0)
    prr_signal = bool(a >= 3 and prr is not None and prr >= 2.0 and chi2 is not None and chi2 >= 4.0)
    ic_signal = bool(a >= 3 and ic025 is not None and ic025 > 0.0)

    positive_methods = sum([ror_signal, prr_signal, ic_signal])
    if positive_methods == 3:
        strength = "Strong"
    elif positive_methods >= 1:
        strength = "Moderate"
    else:
        strength = "None"

    return {
        "contingency": {"a": a, "b": b, "c": c, "d": d, "N": n},
        "expected": _round(expected, 2),
        "ror": _round(ror, 3),
        "ror_ci_95": [_round(ror_ci_low, 3), _round(ror_ci_high, 3)],
        "prr": _round(prr, 3),
        "prr_ci_95": [_round(prr_ci_low, 3), _round(prr_ci_high, 3)],
        "chi2_yates": _round(chi2, 2),
        "ic": _round(ic, 3),
        "ic025": _round(ic025, 3),
        "criteria": {
            "ror_positive": ror_signal,
            "prr_evans_positive": prr_signal,
            "ic_bcpnn_positive": ic_signal,
        },
        "signal_detected": positive_methods > 0,
        "signal_strength": strength,
    }


def _aggregate_years(date_counts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate openFDA receivedate daily counts into yearly totals."""
    yearly: Counter[str] = Counter()
    for row in date_counts:
        raw = str(row.get("term", ""))
        if len(raw) >= 4 and raw[:4].isdigit():
            yearly[raw[:4]] += int(row.get("count", 0))
    return [{"year": y, "count": c} for y, c in sorted(yearly.items())]


def explore_drug(
    client: OpenFDAClient,
    drug: str,
    qf: QueryFilter | None = None,
    top_n: int = 20,
) -> dict[str, Any]:
    """Run multi-dimensional openFDA aggregation profile for a drug."""
    qf = qf or QueryFilter()
    base_clauses = [build_drug_clause(drug, suspect_only=qf.suspect_only)] + build_filter_clauses(qf)
    base_search = combine_clauses(base_clauses)

    total_reports = client.count_total(base_search)
    serious_reports = client.count_total(combine_clauses(base_clauses + ["serious:1"]))
    fatal_reports = client.count_total(combine_clauses(base_clauses + ["seriousnessdeath:1"]))
    hosp_reports = client.count_total(combine_clauses(base_clauses + ["seriousnesshospitalization:1"]))
    lt_reports = client.count_total(combine_clauses(base_clauses + ["seriousnesslifethreatening:1"]))

    top_reactions = client.count_field("patient.reaction.reactionmeddrapt.exact", search=base_search, limit=top_n)
    raw_dates = client.count_field("receivedate", search=base_search, limit=None)
    annual_trend = _aggregate_years(raw_dates)

    sex_raw = client.count_field("patient.patientsex", search=base_search, limit=10)
    sex_breakdown = [
        {"label": SEX_MAP.get(str(r["term"]), f"Code {r['term']}"), "code": str(r["term"]), "count": r["count"]}
        for r in sex_raw
    ]

    age_raw = client.count_field("patient.patientagegroup", search=base_search, limit=10)
    age_breakdown = [
        {"label": AGE_GROUP_MAP.get(str(r["term"]), f"Code {r['term']}"), "code": str(r["term"]), "count": r["count"]}
        for r in age_raw
    ]

    countries = client.count_field("occurcountry.exact", search=base_search, limit=15)
    reporters_raw = client.count_field("primarysource.qualification", search=base_search, limit=10)
    reporters = [
        {"label": QUALIFICATION_MAP.get(str(r["term"]), f"Code {r['term']}"), "code": str(r["term"]), "count": r["count"]}
        for r in reporters_raw
    ]

    return {
        "study_type": "drug_exploration",
        "drug": drug,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "totals": {
            "total_reports": total_reports,
            "serious_reports": serious_reports,
            "serious_pct": _round((serious_reports / total_reports) * 100, 1) if total_reports else 0.0,
            "fatal_reports": fatal_reports,
            "fatal_pct": _round((fatal_reports / total_reports) * 100, 1) if total_reports else 0.0,
            "hospitalization_reports": hosp_reports,
            "life_threatening_reports": lt_reports,
        },
        "top_reactions": top_reactions,
        "annual_trend": annual_trend,
        "demographics": {
            "sex": sex_breakdown,
            "age_groups": age_breakdown,
        },
        "top_countries": countries,
        "reporter_qualifications": reporters,
    }


def explore_event(
    client: OpenFDAClient,
    event_pt: str,
    qf: QueryFilter | None = None,
    top_n: int = 20,
) -> dict[str, Any]:
    """Run multi-dimensional openFDA aggregation profile for a MedDRA Preferred Term."""
    qf = qf or QueryFilter()
    base_clauses = [build_event_clause(event_pt)] + build_filter_clauses(qf)
    base_search = combine_clauses(base_clauses)

    total_reports = client.count_total(base_search)
    serious_reports = client.count_total(combine_clauses(base_clauses + ["serious:1"]))
    fatal_reports = client.count_total(combine_clauses(base_clauses + ["seriousnessdeath:1"]))

    top_drugs = client.count_field("patient.drug.openfda.generic_name.exact", search=base_search, limit=top_n)
    if not top_drugs:
        top_drugs = client.count_field("patient.drug.medicinalproduct.exact", search=base_search, limit=top_n)

    raw_dates = client.count_field("receivedate", search=base_search, limit=None)
    annual_trend = _aggregate_years(raw_dates)
    countries = client.count_field("occurcountry.exact", search=base_search, limit=15)

    return {
        "study_type": "event_exploration",
        "event_pt": event_pt,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "totals": {
            "total_reports": total_reports,
            "serious_reports": serious_reports,
            "serious_pct": _round((serious_reports / total_reports) * 100, 1) if total_reports else 0.0,
            "fatal_reports": fatal_reports,
            "fatal_pct": _round((fatal_reports / total_reports) * 100, 1) if total_reports else 0.0,
        },
        "top_drugs": top_drugs,
        "annual_trend": annual_trend,
        "top_countries": countries,
    }


# Minimal mechanical UK (MedDRA) <-> US (FDA SPL) spelling variants
_UK_TO_US_SPELLING = (
    ("diarrhoea", "diarrhea"),
    ("haemorrhage", "hemorrhage"),
    ("anaemia", "anemia"),
    ("oedema", "edema"),
    ("ischaemic", "ischemic"),
    ("ischaemia", "ischemia"),
    ("dyspnoea", "dyspnea"),
    ("leukopenia", "leucopenia"),
    ("oesophag", "esophag"),
)


def _pt_search_variants(event_pt: str) -> list[str]:
    base = event_pt.strip().lower()
    variants = [base]
    alt = base
    for uk, us in _UK_TO_US_SPELLING:
        if uk in alt:
            alt = alt.replace(uk, us)
        elif us in alt:
            alt = alt.replace(us, uk)
    if alt != base:
        variants.append(alt)
    return variants


def check_drug_label(
    client: OpenFDAClient,
    drug: str,
    event_pt: str,
) -> dict[str, Any]:
    """Cross-check an adverse event PT against FDA SPL drug labeling via openFDA drug/label."""
    labels = client.fetch_drug_labels(drug, limit=5)
    if not labels:
        return {
            "drug": drug,
            "event_pt": event_pt,
            "labeled_status": "LABEL_NOT_FOUND",
            "is_labeled": None,
            "matched_sections": [],
            "snippets": [],
            "label_metadata": None,
        }

    variants = _pt_search_variants(event_pt)
    pt_pattern = re.compile("|".join(re.escape(v) for v in variants), re.IGNORECASE)
    # Fallback token search for multi-word PTs (all meaningful tokens > 3 chars)
    tokens = [t for t in re.findall(r"[a-z0-9]+", variants[0]) if len(t) > 3]

    sections_order = [
        ("boxed_warning", "Boxed Warning"),
        ("contraindications", "Contraindications"),
        ("warnings_and_cautions", "Warnings and Precautions"),
        ("warnings", "Warnings"),
        ("adverse_reactions", "Adverse Reactions"),
        ("precautions", "Precautions"),
    ]

    matched_sections: list[str] = []
    snippets: list[dict[str, str]] = []
    primary_meta: dict[str, Any] | None = None

    for idx, label in enumerate(labels):
        openfda = label.get("openfda", {})
        if idx == 0:
            primary_meta = {
                "brand_name": (openfda.get("brand_name") or [None])[0],
                "generic_name": (openfda.get("generic_name") or [None])[0],
                "manufacturer": (openfda.get("manufacturer_name") or [None])[0],
                "effective_time": label.get("effective_time"),
                "set_id": label.get("set_id"),
            }

        for field_key, display_name in sections_order:
            raw_list = label.get(field_key)
            if not raw_list:
                continue
            text = " ".join(raw_list) if isinstance(raw_list, list) else str(raw_list)
            match = pt_pattern.search(text)
            if match:
                if display_name not in matched_sections:
                    matched_sections.append(display_name)
                start = max(0, match.start() - 120)
                end = min(len(text), match.end() + 180)
                snippet = re.sub(r"\s+", " ", text[start:end]).strip()
                if len(snippets) < 4:
                    snippets.append({"section": display_name, "match_type": "exact", "excerpt": snippet})
            elif len(tokens) >= 2 and all(re.search(rf"\b{re.escape(tok)}", text, re.IGNORECASE) for tok in tokens):
                if display_name not in matched_sections:
                    matched_sections.append(display_name)
                first_hit = re.search(rf"\b{re.escape(tokens[0])}", text, re.IGNORECASE)
                if first_hit and len(snippets) < 4:
                    start = max(0, first_hit.start() - 100)
                    end = min(len(text), first_hit.end() + 180)
                    snippet = re.sub(r"\s+", " ", text[start:end]).strip()
                    snippets.append({"section": display_name, "match_type": "token", "excerpt": snippet})

    if "Boxed Warning" in matched_sections:
        status = "BOXED_WARNING"
        is_labeled = True
    elif any(s in matched_sections for s in ("Warnings and Precautions", "Warnings", "Contraindications")):
        status = "LABELED_WARNING"
        is_labeled = True
    elif any(s in matched_sections for s in ("Adverse Reactions", "Precautions")):
        status = "LABELED_ADVERSE_REACTION"
        is_labeled = True
    else:
        status = "UNLABELED"
        is_labeled = False

    return {
        "drug": drug,
        "event_pt": event_pt,
        "labeled_status": status,
        "is_labeled": is_labeled,
        "matched_sections": matched_sections,
        "snippets": snippets,
        "label_metadata": primary_meta,
    }


def run_disproportionality(
    client: OpenFDAClient,
    drug: str,
    event_pt: str,
    qf: QueryFilter | None = None,
    stratify_by: str | None = None,
    include_label_check: bool = True,
) -> dict[str, Any]:
    """
    Compute live database-wide 2x2 disproportionality (ROR, PRR, Chi2, IC/IC025)
    via 4 exact openFDA count queries, with optional stratification and label cross-check.
    """
    qf = qf or QueryFilter()
    filter_clauses = build_filter_clauses(qf)
    drug_clause = build_drug_clause(drug, suspect_only=qf.suspect_only)
    event_clause = build_event_clause(event_pt)

    a = client.count_total(combine_clauses([drug_clause, event_clause] + filter_clauses))
    drug_total = client.count_total(combine_clauses([drug_clause] + filter_clauses))
    event_total = client.count_total(combine_clauses([event_clause] + filter_clauses))
    grand_total = client.count_total(combine_clauses(filter_clauses) or None)

    overall = compute_2x2_metrics(a, drug_total, event_total, grand_total)

    strata: list[dict[str, Any]] = []
    if stratify_by:
        sb = stratify_by.strip().lower()
        stratum_defs: list[tuple[str, list[str]]] = []
        if sb == "sex":
            stratum_defs = [
                ("Male", ["patient.patientsex:1"]),
                ("Female", ["patient.patientsex:2"]),
            ]
        elif sb == "age_group":
            stratum_defs = [
                ("Pediatric (<18)", ["(patient.patientagegroup:1+patient.patientagegroup:2+patient.patientagegroup:3+patient.patientagegroup:4)"]),
                ("Adult", ["patient.patientagegroup:5"]),
                ("Elderly", ["patient.patientagegroup:6"]),
            ]
        elif sb == "year":
            current_year = datetime.now().year
            years = [str(y) for y in range(current_year - 4, current_year + 1)]
            stratum_defs = [
                (yr, [f"receivedate:[{yr}0101+TO+{yr}1231]"])
                for yr in years
            ]
        elif sb == "seriousness":
            stratum_defs = [
                ("Serious", ["serious:1"]),
                ("Non-Serious", ["serious:2"]),
            ]

        for label_name, extra in stratum_defs:
            sc = filter_clauses + extra
            sa = client.count_total(combine_clauses([drug_clause, event_clause] + sc))
            sd = client.count_total(combine_clauses([drug_clause] + sc))
            se = client.count_total(combine_clauses([event_clause] + sc))
            sn = client.count_total(combine_clauses(sc))
            strata.append(
                {
                    "stratum": label_name,
                    "metrics": compute_2x2_metrics(sa, sd, se, sn),
                }
            )

    label_info = check_drug_label(client, drug, event_pt) if include_label_check else None

    return {
        "study_type": "disproportionality",
        "drug": drug,
        "event_pt": event_pt,
        "filters": qf.to_dict(),
        "stratify_by": stratify_by,
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "overall": overall,
        "strata": strata,
        "label_check": label_info,
    }


def screen_drug_signals(
    client: OpenFDAClient,
    drug: str,
    qf: QueryFilter | None = None,
    top_n: int = 15,
    check_labels: bool = True,
) -> dict[str, Any]:
    """
    Batch disproportionality screening for the top N reported MedDRA PTs of a drug,
    ranking signals by IC025 / ROR and flagging Unlabeled potential safety signals.
    """
    qf = qf or QueryFilter()
    capped_n = min(max(3, top_n), 30)
    filter_clauses = build_filter_clauses(qf)
    drug_clause = build_drug_clause(drug, suspect_only=qf.suspect_only)
    drug_search = combine_clauses([drug_clause] + filter_clauses)

    drug_total = client.count_total(drug_search)
    grand_total = client.count_total(combine_clauses(filter_clauses) or None)
    top_pts = client.count_field("patient.reaction.reactionmeddrapt.exact", search=drug_search, limit=capped_n)

    # Fetch label once for all PTs
    labels = client.fetch_drug_labels(drug, limit=3) if check_labels else []

    signals: list[dict[str, Any]] = []
    for row in top_pts:
        pt = str(row["term"])
        a = int(row["count"])
        event_clause = build_event_clause(pt)
        event_total = client.count_total(combine_clauses([event_clause] + filter_clauses))
        metrics = compute_2x2_metrics(a, drug_total, event_total, grand_total)

        labeled_status = "NOT_CHECKED"
        if check_labels:
            if not labels:
                labeled_status = "LABEL_NOT_FOUND"
            else:
                pt_re = re.compile("|".join(re.escape(v) for v in _pt_search_variants(pt)), re.IGNORECASE)
                bw_text = " ".join(" ".join(lb.get("boxed_warning", [])) for lb in labels)
                warn_text = " ".join(
                    " ".join(lb.get("warnings_and_cautions", []) + lb.get("warnings", []))
                    for lb in labels
                )
                ar_text = " ".join(" ".join(lb.get("adverse_reactions", [])) for lb in labels)
                if pt_re.search(bw_text):
                    labeled_status = "BOXED_WARNING"
                elif pt_re.search(warn_text):
                    labeled_status = "LABELED_WARNING"
                elif pt_re.search(ar_text):
                    labeled_status = "LABELED_ADVERSE_REACTION"
                else:
                    labeled_status = "UNLABELED"

        signals.append(
            {
                "event_pt": pt,
                "case_count": a,
                "ror": metrics["ror"],
                "ror_ci_95": metrics["ror_ci_95"],
                "prr": metrics["prr"],
                "chi2_yates": metrics["chi2_yates"],
                "ic": metrics["ic"],
                "ic025": metrics["ic025"],
                "signal_detected": metrics["signal_detected"],
                "signal_strength": metrics["signal_strength"],
                "labeled_status": labeled_status,
                "priority_flag": bool(metrics["signal_detected"] and labeled_status == "UNLABELED"),
            }
        )

    signals.sort(
        key=lambda x: (
            1 if x["priority_flag"] else 0,
            x["ic025"] if x["ic025"] is not None else -999.0,
            x["case_count"],
        ),
        reverse=True,
    )

    return {
        "study_type": "signal_screening",
        "drug": drug,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "totals": {
            "drug_total_reports": drug_total,
            "database_total_reports": grand_total,
            "screened_pts": len(signals),
            "positive_signals": sum(1 for s in signals if s["signal_detected"]),
            "unlabeled_signals": sum(1 for s in signals if s["priority_flag"]),
        },
        "signals": signals,
    }


def _parse_openfda_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    digits = re.sub(r"[^0-9]", "", str(raw))
    try:
        if len(digits) >= 8:
            return datetime.strptime(digits[:8], "%Y%m%d")
        if len(digits) == 6:
            return datetime.strptime(digits + "15", "%Y%m%d")
        if len(digits) == 4:
            return datetime.strptime(digits + "0701", "%Y%m%d")
    except ValueError:
        return None
    return None


def _normalize_age_years(age_raw: Any, unit_raw: Any) -> float | None:
    if age_raw is None:
        return None
    try:
        val = float(age_raw)
    except (TypeError, ValueError):
        return None
    if val < 0:
        return None
    unit = str(unit_raw or "801").strip()
    if unit == "800":  # Decade
        return val * 10.0
    if unit == "801":  # Year
        return val
    if unit == "802":  # Month
        return val / 12.0
    if unit == "803":  # Week
        return val / 52.14
    if unit == "804":  # Day
        return val / 365.25
    if unit == "805":  # Hour
        return val / 8766.0
    return val if val <= 120 else None


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * pct
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def analyze_cohort(
    client: OpenFDAClient,
    drug: str,
    event_pt: str | None = None,
    qf: QueryFilter | None = None,
    max_cases: int = 200,
) -> dict[str, Any]:
    """
    Fetch structured openFDA FAERS reports for a Drug (or Drug-Event pair),
    deduplicate by safetyreportid (keeping highest version), and compute:
      - Time-to-Onset (TTO) statistics & distribution bins
      - Structured Dechallenge (actiondrug) & Rechallenge (drugrecurreadministration)
      - Demographics, Seriousness, Outcomes, Co-medications, Co-occurring PTs
      - Normalized Case Line-Listing
    """
    qf = qf or QueryFilter()
    clauses = [build_drug_clause(drug, suspect_only=qf.suspect_only)]
    if event_pt:
        clauses.append(build_event_clause(event_pt))
    clauses.extend(build_filter_clauses(qf))
    search = combine_clauses(clauses)

    fetched = client.fetch_events(search, max_records=max_cases)
    raw_cases = fetched["results"]

    # Step 1: Deduplicate by safetyreportid (keep highest safetyreportversion)
    by_id: dict[str, dict[str, Any]] = {}
    id_dupes_removed = 0
    for item in raw_cases:
        rid = str(item.get("safetyreportid", "")).strip()
        if not rid:
            continue
        ver = int(item.get("safetyreportversion") or 1)
        existing = by_id.get(rid)
        if existing is None:
            by_id[rid] = item
        else:
            id_dupes_removed += 1
            if ver > int(existing.get("safetyreportversion") or 1):
                by_id[rid] = item

    deduped_cases = list(by_id.values())

    # Step 2: Detect potential structural duplicates across different safetyreportids
    fingerprints: Counter[str] = Counter()
    suspect_drug_upper = drug.strip().upper()
    target_pt_lower = (event_pt or "").strip().lower()

    sex_counts: Counter[str] = Counter()
    age_bins: Counter[str] = Counter()
    seriousness_counts: Counter[str] = Counter()
    outcome_counts: Counter[str] = Counter()
    action_drug_counts: Counter[str] = Counter()
    rechallenge_counts: Counter[str] = Counter()
    role_counts: Counter[str] = Counter()
    comed_counts: Counter[str] = Counter()
    co_pt_counts: Counter[str] = Counter()
    country_counts: Counter[str] = Counter()
    reporter_counts: Counter[str] = Counter()
    year_counts: Counter[str] = Counter()

    tto_days_list: list[float] = []
    age_years_list: list[float] = []
    line_listing: list[dict[str, Any]] = []

    for item in deduped_cases:
        rid = str(item.get("safetyreportid", ""))
        ver = str(item.get("safetyreportversion", "1"))
        recv_raw = str(item.get("receivedate", ""))
        recv_dt = _parse_openfda_date(recv_raw)
        if len(recv_raw) >= 4 and recv_raw[:4].isdigit():
            year_counts[recv_raw[:4]] += 1

        country = str(item.get("occurcountry") or item.get("primarysourcecountry") or "Unknown").upper()
        country_counts[country] += 1

        qual_code = str((item.get("primarysource") or {}).get("qualification", ""))
        reporter_label = QUALIFICATION_MAP.get(qual_code, "Unknown")
        reporter_counts[reporter_label] += 1

        patient = item.get("patient") or {}
        sex_label = SEX_MAP.get(str(patient.get("patientsex", "")), "Unknown")
        sex_counts[sex_label] += 1

        age_yrs = _normalize_age_years(patient.get("patientonsetage"), patient.get("patientonsetageunit"))
        if age_yrs is not None and 0 <= age_yrs <= 120:
            age_years_list.append(age_yrs)
            if age_yrs < 18:
                age_bins["<18"] += 1
            elif age_yrs < 45:
                age_bins["18-44"] += 1
            elif age_yrs < 65:
                age_bins["45-64"] += 1
            elif age_yrs < 75:
                age_bins["65-74"] += 1
            else:
                age_bins["75+"] += 1
        else:
            age_bins["Unknown"] += 1

        # Seriousness flags
        serious_flags: list[str] = []
        if item.get("seriousnessdeath") == "1":
            seriousness_counts["Death"] += 1
            serious_flags.append("Death")
        if item.get("seriousnesslifethreatening") == "1":
            seriousness_counts["Life-Threatening"] += 1
            serious_flags.append("Life-Threatening")
        if item.get("seriousnesshospitalization") == "1":
            seriousness_counts["Hospitalization"] += 1
            serious_flags.append("Hospitalization")
        if item.get("seriousnessdisabling") == "1":
            seriousness_counts["Disability"] += 1
            serious_flags.append("Disability")
        if item.get("seriousnesscongenitalanomali") == "1":
            seriousness_counts["Congenital Anomaly"] += 1
            serious_flags.append("Congenital")
        if item.get("seriousnessother") == "1":
            seriousness_counts["Other Serious"] += 1
            serious_flags.append("Other")

        # Reactions
        reactions = patient.get("reaction") or []
        case_pts: list[str] = []
        case_outcome = "Unknown"
        for rx in reactions:
            pt_name = str(rx.get("reactionmeddrapt", "")).strip()
            if pt_name:
                case_pts.append(pt_name)
                if pt_name.lower() != target_pt_lower:
                    co_pt_counts[pt_name] += 1
            oc = str(rx.get("reactionoutcome", ""))
            if oc in OUTCOME_MAP:
                if not target_pt_lower or pt_name.lower() == target_pt_lower:
                    case_outcome = OUTCOME_MAP[oc]
        outcome_counts[case_outcome] += 1

        # Drugs: target drug TTO, actiondrug, rechallenge, and co-medications
        drugs = patient.get("drug") or []
        case_tto: float | None = None
        case_action = "Unknown"
        case_rechallenge = "Unknown"
        case_role = "Unknown"
        comeds_in_case: list[str] = []

        for d_rec in drugs:
            med = str(d_rec.get("medicinalproduct", "")).strip()
            openfda_d = d_rec.get("openfda") or {}
            names_pool = [med.upper()] + [
                str(x).upper()
                for field in ("generic_name", "substance_name", "brand_name")
                for x in (openfda_d.get(field) or [])
            ]
            is_target = any(suspect_drug_upper in nm for nm in names_pool if nm)
            role_code = str(d_rec.get("drugcharacterization", ""))

            if is_target:
                role_label = DRUG_ROLE_MAP.get(role_code, "Unknown")
                case_role = role_label
                role_counts[role_label] += 1

                act_code = str(d_rec.get("actiondrug", ""))
                if act_code in ACTION_DRUG_MAP:
                    case_action = ACTION_DRUG_MAP[act_code]
                    action_drug_counts[case_action] += 1

                rech_code = str(d_rec.get("drugrecurreadministration", ""))
                if rech_code in RECHALLENGE_MAP:
                    case_rechallenge = RECHALLENGE_MAP[rech_code]
                    rechallenge_counts[case_rechallenge] += 1

                # TTO calculation: event receipt/end date - drug start date
                start_dt = _parse_openfda_date(d_rec.get("drugstartdate"))
                ref_dt = _parse_openfda_date(d_rec.get("drugenddate")) or recv_dt
                if start_dt and ref_dt:
                    delta = (ref_dt - start_dt).days
                    if 0 <= delta <= 3650:
                        if case_tto is None or delta < case_tto:
                            case_tto = float(delta)
            else:
                label_med = (openfda_d.get("generic_name") or [med])[0]
                if label_med:
                    comed_counts[str(label_med).upper()] += 1
                    comeds_in_case.append(str(label_med).upper())

        if case_tto is not None:
            tto_days_list.append(case_tto)

        fp = f"{sex_label}|{round(age_yrs) if age_yrs else 'NA'}|{country}|{recv_raw[:6]}|{'|'.join(sorted(case_pts[:3]))}"
        fingerprints[fp] += 1

        line_listing.append(
            {
                "safetyreportid": rid,
                "version": ver,
                "receivedate": recv_raw,
                "country": country,
                "sex": sex_label,
                "age_years": _round(age_yrs, 1),
                "drug_role": case_role,
                "serious": item.get("serious") == "1",
                "seriousness_flags": serious_flags,
                "outcome": case_outcome,
                "tto_days": int(case_tto) if case_tto is not None else None,
                "action_drug": case_action,
                "rechallenge": case_rechallenge,
                "reporter": reporter_label,
                "reactions": case_pts[:8],
                "comedications": comeds_in_case[:6],
            }
        )

    # TTO Summary & Bins
    tto_sorted = sorted(tto_days_list)
    tto_bins = {"0-7d": 0, "8-30d": 0, "31-90d": 0, "91-180d": 0, "181-365d": 0, ">365d": 0}
    for d in tto_sorted:
        if d <= 7:
            tto_bins["0-7d"] += 1
        elif d <= 30:
            tto_bins["8-30d"] += 1
        elif d <= 90:
            tto_bins["31-90d"] += 1
        elif d <= 180:
            tto_bins["91-180d"] += 1
        elif d <= 365:
            tto_bins["181-365d"] += 1
        else:
            tto_bins[">365d"] += 1

    tto_summary = {
        "valid_n": len(tto_sorted),
        "median_days": _round(_percentile(tto_sorted, 0.5), 1) if tto_sorted else None,
        "q1_days": _round(_percentile(tto_sorted, 0.25), 1) if tto_sorted else None,
        "q3_days": _round(_percentile(tto_sorted, 0.75), 1) if tto_sorted else None,
        "min_days": int(tto_sorted[0]) if tto_sorted else None,
        "max_days": int(tto_sorted[-1]) if tto_sorted else None,
        "bins": [{"bucket": k, "count": v} for k, v in tto_bins.items()],
    }

    suspected_structural_dupes = sum(cnt - 1 for cnt in fingerprints.values() if cnt > 1)
    age_sorted = sorted(age_years_list)

    return {
        "study_type": "cohort_analysis",
        "drug": drug,
        "event_pt": event_pt,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "deduplication": {
            "total_matching_openfda": fetched["total"],
            "fetched_raw_records": len(raw_cases),
            "version_duplicates_removed": id_dupes_removed,
            "unique_cases_analyzed": len(deduped_cases),
            "suspected_structural_duplicates": suspected_structural_dupes,
        },
        "demographics": {
            "median_age_years": _round(_percentile(age_sorted, 0.5), 1) if age_sorted else None,
            "sex": [{"label": k, "count": v} for k, v in sex_counts.most_common()],
            "age_bins": [{"bucket": k, "count": age_bins.get(k, 0)} for k in ("<18", "18-44", "45-64", "65-74", "75+", "Unknown")],
        },
        "seriousness": [{"label": k, "count": v} for k, v in seriousness_counts.most_common()],
        "outcomes": [{"label": k, "count": v} for k, v in outcome_counts.most_common()],
        "time_to_onset": tto_summary,
        "dechallenge_action": [{"label": k, "count": v} for k, v in action_drug_counts.most_common()],
        "rechallenge": [{"label": k, "count": v} for k, v in rechallenge_counts.most_common()],
        "drug_roles": [{"label": k, "count": v} for k, v in role_counts.most_common()],
        "top_comedications": [{"name": k, "count": v} for k, v in comed_counts.most_common(15)],
        "top_cooccurring_reactions": [{"pt": k, "count": v} for k, v in co_pt_counts.most_common(15)],
        "top_countries": [{"term": k, "count": v} for k, v in country_counts.most_common(12)],
        "reporter_qualifications": [{"label": k, "count": v} for k, v in reporter_counts.most_common()],
        "annual_trend": [{"year": y, "count": c} for y, c in sorted(year_counts.items())],
        "cases": line_listing,
    }


def export_study_to_csv(study: dict[str, Any]) -> str:
    """Export tabular rows from a saved study (signal screening or cohort line-listing) as CSV."""
    payload = study.get("payload", {})
    buf = io.StringIO()
    writer = csv.writer(buf)

    if study.get("study_type") == "signal_screening":
        writer.writerow(["Event_PT", "Cases", "ROR", "ROR_95_Low", "ROR_95_High", "PRR", "Chi2_Yates", "IC", "IC025", "Signal_Detected", "Signal_Strength", "Labeled_Status", "Priority_Unlabeled"])
        for s in payload.get("signals", []):
            ci = s.get("ror_ci_95") or [None, None]
            writer.writerow([
                s.get("event_pt"), s.get("case_count"), s.get("ror"), ci[0], ci[1],
                s.get("prr"), s.get("chi2_yates"), s.get("ic"), s.get("ic025"),
                s.get("signal_detected"), s.get("signal_strength"), s.get("labeled_status"),
                s.get("priority_flag"),
            ])
    elif study.get("study_type") == "cohort_analysis":
        writer.writerow(["SafetyReportID", "Version", "ReceiveDate", "Country", "Sex", "Age_Years", "Drug_Role", "Serious", "Seriousness_Flags", "Outcome", "TTO_Days", "Action_Drug", "Rechallenge", "Reporter", "Reactions", "Comedications"])
        for c in payload.get("cases", []):
            writer.writerow([
                c.get("safetyreportid"), c.get("version"), c.get("receivedate"), c.get("country"),
                c.get("sex"), c.get("age_years"), c.get("drug_role"), c.get("serious"),
                "; ".join(c.get("seriousness_flags", [])), c.get("outcome"), c.get("tto_days"),
                c.get("action_drug"), c.get("rechallenge"), c.get("reporter"),
                "; ".join(c.get("reactions", [])), "; ".join(c.get("comedications", [])),
            ])
    elif study.get("study_type") == "custom_query":
        all_items = payload.get("all_items") or []
        if all_items and isinstance(all_items[0], dict):
            headers = list(all_items[0].keys())
            writer.writerow(headers)
            for row in all_items:
                writer.writerow([row.get(h, "") for h in headers])
        else:
            writer.writerow(["Message"])
            writer.writerow(["No matching records found."])
    else:
        writer.writerow(["Key", "Value"])
        for k, v in (study.get("summary") or {}).items():
            writer.writerow([k, v])

    return buf.getvalue()


def export_study_to_json(study: dict[str, Any]) -> str:
    """Export a saved study as clean, formatted JSON (including full dataset rows for custom queries)."""
    import json

    payload = study.get("payload", {})
    if study.get("study_type") == "custom_query":
        doc = {
            "study_id": study.get("id"),
            "title": study.get("title"),
            "created_at": study.get("created_at"),
            "plain_explanation": payload.get("plain_explanation"),
            "api_url": payload.get("api_url"),
            "query_spec": payload.get("query_spec"),
            "totals": payload.get("totals"),
            "items": payload.get("all_items") or [],
            "public_data_notice": PUBLIC_DATA_NOTICE,
        }
        return json.dumps(doc, indent=2, ensure_ascii=False)
    return json.dumps(study, indent=2, ensure_ascii=False)


def export_study_to_markdown(study: dict[str, Any]) -> str:
    """Generate a concise Markdown surveillance brief for a saved study."""
    payload = study.get("payload", {})
    lines = [
        f"# {study.get('title', 'PVS-Open Surveillance Study')}",
        "",
        f"- **Study ID**: `{study.get('id')}`",
        f"- **Type**: `{study.get('study_type')}`",
        f"- **Created**: {study.get('created_at')}",
        f"- **Drug**: {study.get('drug') or 'N/A'}",
        f"- **Event PT**: {study.get('event_pt') or 'N/A'}",
        "",
        f"> **Public Data Scope**: {PUBLIC_DATA_NOTICE}",
        "",
    ]

    stype = study.get("study_type")
    if stype == "disproportionality":
        ov = payload.get("overall", {})
        ci = ov.get("ror_ci_95") or [None, None]
        lines += [
            "## Disproportionality Summary (2x2)",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Cases (a) | {ov.get('contingency', {}).get('a')} |",
            f"| ROR (95% CI) | {ov.get('ror')} ({ci[0]} - {ci[1]}) |",
            f"| PRR | {ov.get('prr')} (Chi2={ov.get('chi2_yates')}) |",
            f"| IC / IC025 | {ov.get('ic')} / {ov.get('ic025')} |",
            f"| Signal Strength | **{ov.get('signal_strength')}** |",
            "",
        ]
        lc = payload.get("label_check")
        if lc:
            lines += [
                "## FDA Drug Label Cross-Check",
                f"- **Status**: `{lc.get('labeled_status')}`",
                f"- **Matched Sections**: {', '.join(lc.get('matched_sections') or ['None'])}",
                "",
            ]
    elif stype == "signal_screening":
        lines += [
            "## Screened Signals",
            "",
            "| Event PT | Cases | ROR (95% CI) | PRR | IC025 | Strength | Label Status |",
            "|---|---:|---:|---:|---:|---|---|",
        ]
        for s in payload.get("signals", []):
            ci = s.get("ror_ci_95") or [None, None]
            lines.append(
                f"| {s['event_pt']} | {s['case_count']} | {s['ror']} ({ci[0]}-{ci[1]}) | {s['prr']} | {s['ic025']} | {s['signal_strength']} | {s['labeled_status']} |"
            )
    elif stype == "cohort_analysis":
        dd = payload.get("deduplication", {})
        tto = payload.get("time_to_onset", {})
        lines += [
            "## Cohort Summary",
            f"- **Total openFDA Matches**: {dd.get('total_matching_openfda')}",
            f"- **Unique Cases Analyzed**: {dd.get('unique_cases_analyzed')} (version dupes removed: {dd.get('version_duplicates_removed')}, suspected structural dupes: {dd.get('suspected_structural_duplicates')})",
            f"- **Median Time-to-Onset**: {tto.get('median_days')} days (IQR: {tto.get('q1_days')} - {tto.get('q3_days')} days, n={tto.get('valid_n')})",
            "",
        ]

    elif stype == "custom_query":
        totals = payload.get("totals") or {}
        lines += [
            "## Query Logic",
            f"- **Plain Explanation**: {payload.get('plain_explanation') or 'N/A'}",
            f"- **openFDA API URL**: `{payload.get('api_url') or 'N/A'}`",
            f"- **Total Matching in FAERS**: {totals.get('total_matching_reports', 0):,} (Fetched: {totals.get('fetched_items', 0):,})",
            "",
        ]
        preview = payload.get("preview_items") or []
        cols = payload.get("columns") or []
        if preview and cols:
            lines.append("## Result Preview (Top 5)")
            lines.append("")
            lines.append("| " + " | ".join(c["label"] for c in cols) + " |")
            lines.append("|" + "|".join("---" for _ in cols) + "|")
            for row in preview[:5]:
                lines.append("| " + " | ".join(str(row.get(c["key"], "")) for c in cols) + " |")
            lines.append("")

    return "\n".join(lines)


def rerun_and_diff_study(
    client: OpenFDAClient,
    baseline_study: dict[str, Any],
) -> dict[str, Any]:
    """
    Re-execute a saved study with identical parameters against live openFDA (bypassing cache)
    and compute a structured longitudinal diff against the saved baseline snapshot.
    """
    stype = baseline_study.get("study_type")
    drug = baseline_study.get("drug")
    event_pt = baseline_study.get("event_pt")
    raw_filters = baseline_study.get("filters") or {}
    qf = QueryFilter(
        date_from=raw_filters.get("date_from"),
        date_to=raw_filters.get("date_to"),
        serious_only=bool(raw_filters.get("serious_only", False)),
        suspect_only=bool(raw_filters.get("suspect_only", False)),
        sex=raw_filters.get("sex"),
        age_group=raw_filters.get("age_group"),
        country=raw_filters.get("country"),
        reporter_qualification=raw_filters.get("reporter_qualification"),
    )

    # Create a cache-bypassing client sharing the same API key / HTTP transport
    live_client = OpenFDAClient(
        store=None,
        api_key=client.api_key,
        timeout=client.timeout,
        http_client=client._external_client,
    )

    baseline_payload = baseline_study.get("payload") or {}

    if stype == "disproportionality" and drug and event_pt:
        current_payload = run_disproportionality(
            live_client,
            drug=drug,
            event_pt=event_pt,
            qf=qf,
            stratify_by=baseline_payload.get("stratify_by"),
            include_label_check=True,
        )
        base_ov = baseline_payload.get("overall") or {}
        cur_ov = current_payload.get("overall") or {}
        base_cases = int((base_ov.get("contingency") or {}).get("a") or 0)
        cur_cases = int((cur_ov.get("contingency") or {}).get("a") or 0)
        base_ror = base_ov.get("ror")
        cur_ror = cur_ov.get("ror")
        base_ic = base_ov.get("ic025")
        cur_ic = cur_ov.get("ic025")
        base_lbl = (baseline_payload.get("label_check") or {}).get("labeled_status")
        cur_lbl = (current_payload.get("label_check") or {}).get("labeled_status")

        diff = {
            "baseline_cases": base_cases,
            "current_cases": cur_cases,
            "delta_cases": cur_cases - base_cases,
            "baseline_ror": base_ror,
            "current_ror": cur_ror,
            "delta_ror": _round((cur_ror - base_ror), 3) if (cur_ror is not None and base_ror is not None) else None,
            "baseline_ic025": base_ic,
            "current_ic025": cur_ic,
            "delta_ic025": _round((cur_ic - base_ic), 3) if (cur_ic is not None and base_ic is not None) else None,
            "baseline_label": base_lbl,
            "current_label": cur_lbl,
            "label_changed": base_lbl != cur_lbl,
        }
    elif stype == "drug_exploration" and drug:
        current_payload = explore_drug(live_client, drug=drug, qf=qf, top_n=15)
        base_tot = baseline_payload.get("totals") or {}
        cur_tot = current_payload.get("totals") or {}
        base_cases = int(base_tot.get("total_reports") or 0)
        cur_cases = int(cur_tot.get("total_reports") or 0)
        base_fatal = int(base_tot.get("fatal_reports") or 0)
        cur_fatal = int(cur_tot.get("fatal_reports") or 0)
        diff = {
            "baseline_cases": base_cases,
            "current_cases": cur_cases,
            "delta_cases": cur_cases - base_cases,
            "baseline_fatal": base_fatal,
            "current_fatal": cur_fatal,
            "delta_fatal": cur_fatal - base_fatal,
            "baseline_ror": None,
            "current_ror": None,
            "delta_ror": None,
            "label_changed": False,
        }
    else:
        raise ValueError(
            f"Temporal diff currently supports 'disproportionality' and 'drug_exploration' studies (got '{stype}')."
        )

    return {
        "study_type": "temporal_diff",
        "baseline_study_id": baseline_study.get("id"),
        "baseline_study_type": stype,
        "baseline_created_at": baseline_study.get("created_at"),
        "drug": drug,
        "event_pt": event_pt,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "diff": diff,
        "current_snapshot": current_payload,
    }


def compare_drugs(
    client: OpenFDAClient,
    drug_a: str,
    drug_b: str,
    event_pt: str,
    qf: QueryFilter | None = None,
    include_label_check: bool = True,
) -> dict[str, Any]:
    """
    Run a head-to-head openFDA FAERS disproportionality and label comparison between two drugs
    for the same MedDRA Preferred Term under identical filters.
    """
    qf = qf or QueryFilter()
    res_a = run_disproportionality(
        client, drug=drug_a, event_pt=event_pt, qf=qf, include_label_check=include_label_check
    )
    res_b = run_disproportionality(
        client, drug=drug_b, event_pt=event_pt, qf=qf, include_label_check=include_label_check
    )

    ror_a = (res_a.get("overall") or {}).get("ror")
    ror_b = (res_b.get("overall") or {}).get("ror")
    ratio_a_over_b: float | None = None
    higher_drug: str | None = None
    higher_multiplier: float | None = None

    if ror_a and ror_b and ror_a > 0 and ror_b > 0:
        ratio_a_over_b = _round(ror_a / ror_b, 2)
        if ror_a > ror_b:
            higher_drug = drug_a
            higher_multiplier = _round(ror_a / ror_b, 2)
        elif ror_b > ror_a:
            higher_drug = drug_b
            higher_multiplier = _round(ror_b / ror_a, 2)
        else:
            higher_drug = "Tie"
            higher_multiplier = 1.0

    return {
        "study_type": "drug_comparison",
        "drug_a": drug_a,
        "drug_b": drug_b,
        "event_pt": event_pt,
        "filters": qf.to_dict(),
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "comparison": {
            "ror_a": ror_a,
            "ror_b": ror_b,
            "ratio_a_over_b": ratio_a_over_b,
            "higher_drug": higher_drug,
            "higher_multiplier": higher_multiplier,
            "cases_a": (res_a.get("overall") or {}).get("contingency", {}).get("a", 0),
            "cases_b": (res_b.get("overall") or {}).get("contingency", {}).get("a", 0),
            "label_a": (res_a.get("label_check") or {}).get("labeled_status"),
            "label_b": (res_b.get("label_check") or {}).get("labeled_status"),
        },
        "result_a": res_a,
        "result_b": res_b,
    }


def analyze_emerging_signals(
    client: OpenFDAClient,
    drug: str,
    recent_from: str = "2025-01-01",
    recent_to: str = "2025-12-31",
    prior_from: str = "2023-01-01",
    prior_to: str = "2024-12-31",
    suspect_only: bool = True,
    top_n: int = 15,
) -> dict[str, Any]:
    """
    Detect emerging and surging adverse event reporting patterns for a drug by comparing
    a Recent Window against a Prior Baseline Window, with 100% verifiable openFDA API
    and FDA SPL label provenance (zero hallucination).
    """
    capped_n = min(max(5, top_n), 25)
    qf_recent = QueryFilter(date_from=recent_from, date_to=recent_to, suspect_only=suspect_only)
    qf_prior = QueryFilter(date_from=prior_from, date_to=prior_to, suspect_only=suspect_only)

    drug_clause = build_drug_clause(drug, suspect_only=suspect_only)
    recent_filter_clauses = build_filter_clauses(qf_recent)
    prior_filter_clauses = build_filter_clauses(qf_prior)

    recent_drug_search = combine_clauses([drug_clause] + recent_filter_clauses)
    prior_drug_search = combine_clauses([drug_clause] + prior_filter_clauses)
    recent_bg_search = combine_clauses(recent_filter_clauses)

    recent_drug_total = client.count_total(recent_drug_search)
    prior_drug_total = client.count_total(prior_drug_search)
    recent_db_total = client.count_total(recent_bg_search)

    recent_pts = client.count_field("patient.reaction.reactionmeddrapt.exact", search=recent_drug_search, limit=capped_n)
    prior_pts = client.count_field("patient.reaction.reactionmeddrapt.exact", search=prior_drug_search, limit=100)
    prior_map: dict[str, int] = {str(r["term"]).upper(): int(r["count"]) for r in prior_pts}

    # Fetch FDA SPL labels once and capture exact provenance + verbatim excerpts for AI wording check
    labels = client.fetch_drug_labels(drug, limit=3)
    label_source: dict[str, Any] | None = None
    bw_text = ""
    warn_text = ""
    ar_text = ""
    if labels:
        first = labels[0]
        ofda = first.get("openfda") or {}
        label_source = {
            "brand_name": (ofda.get("brand_name") or [None])[0],
            "generic_name": (ofda.get("generic_name") or [None])[0],
            "manufacturer": (ofda.get("manufacturer_name") or [None])[0],
            "set_id": first.get("set_id"),
            "effective_time": first.get("effective_time"),
        }
        bw_text = " ".join(" ".join(lb.get("boxed_warning", [])) for lb in labels)
        warn_text = " ".join(
            " ".join(lb.get("warnings_and_cautions", []) + lb.get("warnings", []))
            for lb in labels
        )
        ar_text = " ".join(" ".join(lb.get("adverse_reactions", [])) for lb in labels)

    # Compact verbatim excerpts from the primary label so AI can verify wording variants without hallucinating
    def _clip(text: str, limit: int = 1600) -> str:
        clean = re.sub(r"\s+", " ", text).strip()
        return clean[:limit]

    events: list[dict[str, Any]] = []
    for row in recent_pts:
        pt = str(row["term"])
        recent_cnt = int(row["count"])
        prior_cnt = prior_map.get(pt.upper(), 0)

        recent_share = (recent_cnt / recent_drug_total * 100.0) if recent_drug_total > 0 else 0.0
        prior_share = (prior_cnt / prior_drug_total * 100.0) if prior_drug_total > 0 else 0.0

        if prior_share > 0:
            share_ratio: float | None = _round(recent_share / prior_share, 2)
        elif recent_cnt > 0 and prior_drug_total > 0:
            share_ratio = None  # Absent from prior Top 100 baseline
        else:
            share_ratio = None

        # Live 2x2 disproportionality in the recent window
        ev_clause = build_event_clause(pt)
        recent_ev_total = client.count_total(combine_clauses([ev_clause] + recent_filter_clauses))
        metrics = compute_2x2_metrics(recent_cnt, recent_drug_total, recent_ev_total, recent_db_total)

        # Deterministic FDA label exact/UK-US check
        if not labels:
            labeled_status = "LABEL_NOT_FOUND"
        else:
            pt_re = re.compile("|".join(re.escape(v) for v in _pt_search_variants(pt)), re.IGNORECASE)
            if pt_re.search(bw_text):
                labeled_status = "BOXED_WARNING"
            elif pt_re.search(warn_text):
                labeled_status = "LABELED_WARNING"
            elif pt_re.search(ar_text):
                labeled_status = "LABELED_ADVERSE_REACTION"
            else:
                labeled_status = "UNLABELED"

        is_surging = bool(
            (share_ratio is not None and share_ratio >= 1.5 and recent_cnt >= 20)
            or (prior_cnt == 0 and recent_cnt >= 20)
        )
        is_unmatched = labeled_status == "UNLABELED"

        if is_unmatched and prior_cnt == 0 and metrics["signal_detected"]:
            category = "NEWLY_EMERGING"
        elif is_surging and metrics["signal_detected"]:
            category = "SURGING"
        elif is_unmatched and metrics["signal_detected"]:
            category = "UNMATCHED_CHECK_WORDING"
        else:
            category = "ESTABLISHED"

        events.append(
            {
                "event_pt": pt,
                "category": category,
                "recent_count": recent_cnt,
                "prior_count": prior_cnt,
                "recent_share_pct": _round(recent_share, 2),
                "prior_share_pct": _round(prior_share, 2),
                "share_ratio": share_ratio,
                "recent_ror": metrics["ror"],
                "recent_ror_ci_95": metrics["ror_ci_95"],
                "recent_ic025": metrics["ic025"],
                "signal_detected": metrics["signal_detected"],
                "signal_strength": metrics["signal_strength"],
                "labeled_status": labeled_status,
            }
        )

    surging_list = sorted(
        [e for e in events if e["category"] in ("SURGING", "NEWLY_EMERGING")],
        key=lambda x: (
            1 if x["prior_count"] == 0 else 0,
            x["share_ratio"] if x["share_ratio"] is not None else 999.0,
            x["recent_count"],
        ),
        reverse=True,
    )
    unmatched_list = sorted(
        [e for e in events if e["labeled_status"] == "UNLABELED" and e["signal_detected"]],
        key=lambda x: (x["recent_ic025"] if x["recent_ic025"] is not None else -999.0, x["recent_count"]),
        reverse=True,
    )

    # Reproducible, key-free public openFDA URLs for 100% audit provenance
    from pvs_open.openfda_client import OPENFDA_EVENT_URL, OPENFDA_LABEL_URL
    from urllib.parse import quote

    clean_drug = drug.strip().upper()
    enc_drug = quote(clean_drug, safe=" -/")
    label_query_url = (
        f'{OPENFDA_LABEL_URL}?search=openfda.generic_name.exact:"{enc_drug}"'
        f'+openfda.substance_name.exact:"{enc_drug}"+openfda.brand_name.exact:"{enc_drug}"&limit=3'
    )

    provenance = {
        "source_system": "openFDA Public API (FAERS drug/event + SPL drug/label)",
        "windows": {
            "recent": {"from": recent_from, "to": recent_to, "drug_total_reports": recent_drug_total, "db_total_reports": recent_db_total},
            "prior": {"from": prior_from, "to": prior_to, "drug_total_reports": prior_drug_total},
        },
        "label_source": label_source,
        "verifiable_urls": {
            "recent_top_events": f"{OPENFDA_EVENT_URL}?search={recent_drug_search}&count=patient.reaction.reactionmeddrapt.exact&limit={capped_n}",
            "prior_top_events": f"{OPENFDA_EVENT_URL}?search={prior_drug_search}&count=patient.reaction.reactionmeddrapt.exact&limit=100",
            "fda_label_spl": label_query_url,
        },
        "grounding_rule": (
            "ZERO-HALLUCINATION RULE: Cite ONLY exact counts, ratios, MedDRA PTs, SPL set_id, and verbatim "
            "label excerpts returned in this payload. When classifying an unmatched PT as a 'Wording Variant' "
            "vs 'Truly New/Unlabeled', quote the exact matching phrase from `verbatim_label_excerpts` or state "
            "explicitly that no matching wording appears in the sampled SPL sections."
        ),
    }

    return {
        "study_type": "emerging_signals",
        "drug": drug,
        "filters": {
            "recent_from": recent_from,
            "recent_to": recent_to,
            "prior_from": prior_from,
            "prior_to": prior_to,
            "suspect_only": suspect_only,
        },
        "public_data_notice": PUBLIC_DATA_NOTICE,
        "totals": {
            "recent_drug_reports": recent_drug_total,
            "prior_drug_reports": prior_drug_total,
            "screened_recent_pts": len(events),
            "newly_emerging_count": sum(1 for e in events if e["category"] == "NEWLY_EMERGING"),
            "surging_count": sum(1 for e in events if e["category"] == "SURGING"),
            "unmatched_label_count": len(unmatched_list),
        },
        "surging_events": surging_list,
        "unmatched_events": unmatched_list,
        "all_screened_events": events,
        "verbatim_label_excerpts": {
            "boxed_warning": _clip(bw_text, 1000),
            "warnings": _clip(warn_text, 2200),
            "adverse_reactions": _clip(ar_text, 2200),
        },
        "provenance": provenance,
    }

