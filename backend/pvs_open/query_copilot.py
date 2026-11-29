"""AI-Native Interactive Query Co-Pilot: pre-flight diagnostics, term resolution, and confirmed custom queries."""

from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from pvs_open.openfda_client import (
    AGE_GROUP_MAP,
    DRUG_ROLE_MAP,
    OPENFDA_EVENT_URL,
    PUBLIC_DATA_NOTICE,
    QUALIFICATION_MAP,
    SEX_MAP,
    OpenFDAClient,
    combine_clauses,
    normalize_date_bound,
    sanitize_term,
)

# Friendly aliases -> openFDA E2B numeric codes
_SEX_ALIASES = {
    "1": "1",
    "m": "1",
    "male": "1",
    "2": "2",
    "f": "2",
    "female": "2",
}

_AGE_GROUP_ALIASES = {
    "1": "1",
    "neonate": "1",
    "2": "2",
    "infant": "2",
    "3": "3",
    "child": "3",
    "pediatric": "3",
    "4": "4",
    "adolescent": "4",
    "teen": "4",
    "5": "5",
    "adult": "5",
    "6": "6",
    "elderly": "6",
    "senior": "6",
    "geriatric": "6",
}

_DRUG_ROLE_ALIASES = {
    "1": "1",
    "suspect": "1",
    "primary": "1",
    "primary_suspect": "1",
    "ps": "1",
    "2": "2",
    "concomitant": "2",
    "c": "2",
    "3": "3",
    "interacting": "3",
    "i": "3",
}

_QUALIFICATION_ALIASES: dict[str, list[str]] = {
    "1": ["1"],
    "physician": ["1"],
    "doctor": ["1"],
    "md": ["1"],
    "2": ["2"],
    "pharmacist": ["2"],
    "3": ["3"],
    "other_hp": ["3"],
    "other health professional": ["3"],
    "nurse": ["3"],
    "hcp": ["1", "2", "3"],
    "health_professional": ["1", "2", "3"],
    "healthcare_professional": ["1", "2", "3"],
    "4": ["4"],
    "lawyer": ["4"],
    "attorney": ["4"],
    "5": ["5"],
    "consumer": ["5"],
    "patient": ["5"],
    "non-hp": ["5"],
}

_SERIOUS_OUTCOME_FIELDS: dict[str, tuple[str, str]] = {
    "death": ("seriousnessdeath:1", "Fatal / Death"),
    "fatal": ("seriousnessdeath:1", "Fatal / Death"),
    "hospitalization": ("seriousnesshospitalization:1", "Hospitalization"),
    "life_threatening": ("seriousnesslifethreatening:1", "Life-Threatening"),
    "disability": ("seriousnessdisabling:1", "Disability"),
    "congenital_anomaly": ("seriousnesscongenitalanomali:1", "Congenital Anomaly"),
    "other_serious": ("seriousnessother:1", "Other Serious Medical Event"),
}

# Lightweight lay-term hints to help openFDA token search when users type everyday symptoms
_LAY_SYMPTOM_HINTS: dict[str, list[str]] = {
    "stomach pain": ["abdominal pain", "gastrointestinal pain"],
    "stomach ache": ["abdominal pain"],
    "belly pain": ["abdominal pain"],
    "hair loss": ["alopecia"],
    "diarrhea": ["diarrhoea"],
    "heart attack": ["myocardial infarction"],
    "stroke": ["cerebrovascular accident"],
    "blood clot": ["thrombosis", "embolism"],
    "liver injury": ["hepatic", "liver injury", "transaminases"],
    "liver damage": ["hepatic", "liver injury"],
    "kidney injury": ["renal injury", "acute kidney injury"],
    "kidney failure": ["renal failure", "acute kidney injury"],
    "high blood pressure": ["hypertension"],
    "low blood pressure": ["hypotension"],
    "low blood sugar": ["hypoglycaemia"],
    "high blood sugar": ["hyperglycaemia"],
    "heart palpitations": ["palpitations"],
    "racing heart": ["tachycardia", "palpitations"],
    "shortness of breath": ["dyspnoea"],
    "trouble breathing": ["dyspnoea"],
    "weight loss": ["weight decreased"],
    "weight gain": ["weight increased"],
    "allergic reaction": ["hypersensitivity", "anaphylactic"],
    "swelling": ["oedema", "angioedema", "swelling"],
    "dizziness": ["dizziness", "vertigo"],
    "tiredness": ["fatigue", "asthenia"],
    "insomnia": ["insomnia"],
    "vision loss": ["blindness", "visual impairment", "optic neuropathy"],
}

GROUP_BY_FIELDS: dict[str, tuple[str, str]] = {
    "reaction": ("patient.reaction.reactionmeddrapt.exact", "Adverse Event (MedDRA PT)"),
    "year": ("receivedate", "Report Year"),
    "country": ("occurcountry.exact", "Country"),
    "indication": ("patient.drug.drugindication.exact", "Indication"),
    "drug": ("patient.drug.medicinalproduct.exact", "Reported Drug Name"),
    "reporter": ("primarysource.qualification", "Reporter Type"),
    "sex": ("patient.patientsex", "Patient Sex"),
    "age_group": ("patient.patientagegroup", "Age Group"),
}


@dataclass
class CustomQuerySpec:
    """Confirmed or draft structured FAERS query specification."""

    drug: str | None = None
    drug_scope: str = "all"  # "all" | "brand" | "generic" | "substance"
    drug_role: str | None = None  # "1" (Suspect), "2" (Concomitant), "3" (Interacting)
    reactions: list[str] = field(default_factory=list)
    indication: str | None = None
    country: str | None = None
    reporter_qualifications: list[str] = field(default_factory=list)
    sex: str | None = None
    age_group: str | None = None
    serious_only: bool = False
    serious_outcome: str | None = None
    date_from: str | None = None
    date_to: str | None = None

    def normalized(self) -> CustomQuerySpec:
        scope = (self.drug_scope or "all").strip().lower()
        if scope not in {"all", "brand", "generic", "substance"}:
            scope = "all"

        role = None
        if self.drug_role:
            role = _DRUG_ROLE_ALIASES.get(self.drug_role.strip().lower())

        sex_code = _SEX_ALIASES.get(self.sex.strip().lower()) if self.sex else None
        age_code = _AGE_GROUP_ALIASES.get(self.age_group.strip().lower()) if self.age_group else None

        quals: list[str] = []
        for raw_q in self.reporter_qualifications or []:
            mapped = _QUALIFICATION_ALIASES.get(str(raw_q).strip().lower(), [])
            for code in mapped:
                if code not in quals:
                    quals.append(code)

        rx_clean = [sanitize_term(r) for r in (self.reactions or []) if sanitize_term(r)]
        outcome_key = self.serious_outcome.strip().lower().replace(" ", "_") if self.serious_outcome else None
        if outcome_key and outcome_key not in _SERIOUS_OUTCOME_FIELDS:
            outcome_key = None

        return CustomQuerySpec(
            drug=sanitize_term(self.drug) if self.drug else None,
            drug_scope=scope,
            drug_role=role,
            reactions=rx_clean,
            indication=sanitize_term(self.indication) if self.indication else None,
            country=sanitize_term(self.country).upper() if self.country else None,
            reporter_qualifications=quals,
            sex=sex_code,
            age_group=age_code,
            serious_only=bool(self.serious_only),
            serious_outcome=outcome_key,
            date_from=self.date_from.strip() if self.date_from else None,
            date_to=self.date_to.strip() if self.date_to else None,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "drug": self.drug,
            "drug_scope": self.drug_scope,
            "drug_role": self.drug_role,
            "reactions": self.reactions,
            "indication": self.indication,
            "country": self.country,
            "reporter_qualifications": self.reporter_qualifications,
            "sex": self.sex,
            "age_group": self.age_group,
            "serious_only": self.serious_only,
            "serious_outcome": self.serious_outcome,
            "date_from": self.date_from,
            "date_to": self.date_to,
        }


def _build_scoped_drug_clause(drug: str, scope: str = "all") -> str:
    clean = sanitize_term(drug).upper()
    encoded = quote(clean, safe=" -/")
    if scope == "brand":
        return f'patient.drug.openfda.brand_name.exact:"{encoded}"'
    if scope == "generic":
        return f'patient.drug.openfda.generic_name.exact:"{encoded}"'
    if scope == "substance":
        return f'patient.drug.openfda.substance_name.exact:"{encoded}"'
    return (
        f'(patient.drug.openfda.generic_name.exact:"{encoded}"'
        f'+patient.drug.openfda.substance_name.exact:"{encoded}"'
        f'+patient.drug.openfda.brand_name.exact:"{encoded}"'
        f'+patient.drug.medicinalproduct:"{encoded}")'
    )


def build_custom_query_steps(spec: CustomQuerySpec) -> list[dict[str, str]]:
    """
    Convert a CustomQuerySpec into an ordered list of filter steps:
    [{key, label, value_display, clause}, ...].
    """
    s = spec.normalized()
    steps: list[dict[str, str]] = []

    if s.drug:
        scope_label = {
            "all": "All drug fields (brand/generic/substance)",
            "brand": "Brand name only",
            "generic": "Generic name only",
            "substance": "Active substance only",
        }[s.drug_scope]
        steps.append(
            {
                "key": "drug",
                "label": "Drug",
                "value_display": f"{s.drug} ({scope_label})",
                "clause": _build_scoped_drug_clause(s.drug, s.drug_scope),
            }
        )

    if s.drug_role:
        steps.append(
            {
                "key": "drug_role",
                "label": "Drug Role",
                "value_display": DRUG_ROLE_MAP.get(s.drug_role, s.drug_role),
                "clause": f"patient.drug.drugcharacterization:{s.drug_role}",
            }
        )

    if s.reactions:
        if len(s.reactions) == 1:
            enc = quote(s.reactions[0], safe=" -/(),")
            clause = f'patient.reaction.reactionmeddrapt.exact:"{enc}"'
        else:
            parts = [f'patient.reaction.reactionmeddrapt.exact:"{quote(r, safe=" -/(),")}"' for r in s.reactions]
            clause = f"({'+'.join(parts)})"
        steps.append(
            {
                "key": "reactions",
                "label": "Adverse Event (MedDRA PT)",
                "value_display": " OR ".join(s.reactions),
                "clause": clause,
            }
        )

    if s.indication:
        enc_ind = quote(s.indication.upper(), safe=" -/(),")
        steps.append(
            {
                "key": "indication",
                "label": "Indication",
                "value_display": s.indication.upper(),
                "clause": f'patient.drug.drugindication.exact:"{enc_ind}"',
            }
        )

    d_from = normalize_date_bound(s.date_from, is_end=False)
    d_to = normalize_date_bound(s.date_to, is_end=True)
    if d_from or d_to:
        lo = d_from or "20040101"
        hi = d_to or "20991231"
        steps.append(
            {
                "key": "date_range",
                "label": "Receive Date",
                "value_display": f"{s.date_from or '2004-01-01'} to {s.date_to or 'present'}",
                "clause": f"receivedate:[{lo}+TO+{hi}]",
            }
        )

    if s.country:
        steps.append(
            {
                "key": "country",
                "label": "Country",
                "value_display": s.country,
                "clause": f'occurcountry:"{quote(s.country, safe="")}"',
            }
        )

    if s.reporter_qualifications:
        if len(s.reporter_qualifications) == 1:
            q = s.reporter_qualifications[0]
            clause = f"primarysource.qualification:{q}"
        else:
            clause = "(" + "+".join(f"primarysource.qualification:{q}" for q in s.reporter_qualifications) + ")"
        labels = [QUALIFICATION_MAP.get(q, q) for q in s.reporter_qualifications]
        steps.append(
            {
                "key": "reporter",
                "label": "Reporter",
                "value_display": " or ".join(labels),
                "clause": clause,
            }
        )

    if s.sex:
        steps.append(
            {
                "key": "sex",
                "label": "Sex",
                "value_display": SEX_MAP.get(s.sex, s.sex),
                "clause": f"patient.patientsex:{s.sex}",
            }
        )

    if s.age_group:
        steps.append(
            {
                "key": "age_group",
                "label": "Age Group",
                "value_display": AGE_GROUP_MAP.get(s.age_group, s.age_group),
                "clause": f"patient.patientagegroup:{s.age_group}",
            }
        )

    if s.serious_only:
        steps.append(
            {
                "key": "serious_only",
                "label": "Seriousness",
                "value_display": "Serious reports only",
                "clause": "serious:1",
            }
        )

    if s.serious_outcome:
        clause, label = _SERIOUS_OUTCOME_FIELDS[s.serious_outcome]
        steps.append(
            {
                "key": "serious_outcome",
                "label": "Serious Outcome",
                "value_display": label,
                "clause": clause,
            }
        )

    return steps


def build_plain_explanation(
    steps: list[dict[str, str]],
    group_by: str | None = None,
) -> str:
    """Generate a crisp, human-readable English description of the exact query logic."""
    if not steps:
        base = "All public FDA FAERS adverse event reports (unfiltered)"
    else:
        parts = [f"{st['label']}: {st['value_display']}" for st in steps]
        base = "Public FDA FAERS reports matching " + " · ".join(parts)

    if group_by and group_by in GROUP_BY_FIELDS:
        _, gb_label = GROUP_BY_FIELDS[group_by]
        return f"{base} — aggregated by {gb_label}."
    return f"{base} — individual structured case records."


def _candidate_search_queries_for_text(field_name: str, text: str) -> list[str]:
    """Build non-exact token search expressions for discovering real openFDA terms."""
    clean = sanitize_term(text).lower()
    queries: list[str] = []

    # 1. Lay symptom hint expansion first if known
    for lay, hints in _LAY_SYMPTOM_HINTS.items():
        if lay in clean:
            for hint in hints:
                toks = [t for t in re.split(r"[^a-z0-9]+", hint.lower()) if len(t) >= 3]
                if toks:
                    queries.append("+AND+".join(f"{field_name}:{quote(t, safe='')}" for t in toks))

    # 2. Direct token AND search from user input
    tokens = [t for t in re.split(r"[^a-z0-9]+", clean) if len(t) >= 3]
    if tokens:
        queries.append("+AND+".join(f"{field_name}:{quote(t, safe='')}" for t in tokens))
        # Also try the longest/most informative single token as fallback
        if len(tokens) > 1:
            longest = max(tokens, key=len)
            queries.append(f"{field_name}:{quote(longest, safe='')}")

    # Deduplicate preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique.append(q)
    return unique


def resolve_terms(
    client: OpenFDAClient,
    drug: str | None = None,
    reaction: str | None = None,
    indication: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """
    Fast, token-efficient entity & term disambiguation against live openFDA FAERS data.
    Helps confirm exact drug scope (brand vs generic/substance) and real MedDRA PTs before querying.
    """
    capped = min(max(3, limit), 15)
    result: dict[str, Any] = {}

    drug_clause: str | None = None
    if drug and sanitize_term(drug):
        clean_drug = sanitize_term(drug).upper()
        all_clause = _build_scoped_drug_clause(clean_drug, "all")
        brand_clause = _build_scoped_drug_clause(clean_drug, "brand")
        generic_clause = _build_scoped_drug_clause(clean_drug, "generic")
        substance_clause = _build_scoped_drug_clause(clean_drug, "substance")

        counts = {
            "all": client.count_total(all_clause),
            "brand": client.count_total(brand_clause),
            "generic": client.count_total(generic_clause),
            "substance": client.count_total(substance_clause),
        }
        drug_clause = all_clause if counts["all"] > 0 else None

        # Discover mapped active substance / generic names & sibling brand products
        mapped_substances: list[dict[str, Any]] = []
        mapped_generics: list[dict[str, Any]] = []
        sibling_brands: list[dict[str, Any]] = []
        if counts["all"] > 0:
            mapped_substances = client.count_field("patient.drug.openfda.substance_name.exact", search=all_clause, limit=5)
            mapped_generics = client.count_field("patient.drug.openfda.generic_name.exact", search=all_clause, limit=5)
            # If user entered a brand name (brand > 0 and generic == 0), inspect the parent substance/generic's brands
            parent_list = mapped_substances or mapped_generics
            parent_scope = "substance" if mapped_substances else "generic"
            if counts["brand"] > 0 and counts["generic"] == 0 and parent_list:
                parent_name = parent_list[0]["term"]
                parent_clause = _build_scoped_drug_clause(parent_name, parent_scope)
                parent_total = client.count_total(parent_clause)
                sibling_brands = client.count_field(
                    "patient.drug.openfda.brand_name.exact", search=parent_clause, limit=6
                )
                result["drug"] = {
                    "input": drug,
                    "scope_counts": counts,
                    "detected_as": "brand_name",
                    "parent_generic_name": parent_name,
                    "parent_scope": parent_scope,
                    "parent_generic_total": parent_total,
                    "sibling_brands": sibling_brands,
                    "scope_ambiguity": parent_total > counts["brand"],
                }
            else:
                sibling_brands = client.count_field(
                    "patient.drug.openfda.brand_name.exact", search=all_clause, limit=6
                )
                result["drug"] = {
                    "input": drug,
                    "scope_counts": counts,
                    "detected_as": "generic_or_substance" if (counts["generic"] > 0 or counts["substance"] > 0) else "medicinalproduct",
                    "mapped_generic_names": mapped_generics,
                    "top_brands": sibling_brands,
                    "scope_ambiguity": False,
                }
        else:
            # Fallback token search on medicinalproduct
            toks = [t for t in re.split(r"[^a-zA-Z0-9]+", clean_drug) if len(t) >= 3]
            suggestions = []
            if toks:
                q = f"patient.drug.medicinalproduct:{quote(toks[0], safe='')}"
                suggestions = client.count_field("patient.drug.medicinalproduct.exact", search=q, limit=capped)
            result["drug"] = {
                "input": drug,
                "scope_counts": counts,
                "detected_as": "not_found",
                "suggestions": suggestions,
                "scope_ambiguity": True,
            }

    if reaction and sanitize_term(reaction):
        clean_rx = sanitize_term(reaction)
        exact_clause = f'patient.reaction.reactionmeddrapt.exact:"{quote(clean_rx, safe=" -/(),")}"'
        exact_search = combine_clauses([drug_clause or "", exact_clause])
        exact_count = client.count_total(exact_search)

        candidates_map: dict[str, int] = {}
        search_queries = _candidate_search_queries_for_text("patient.reaction.reactionmeddrapt", clean_rx)
        keywords = set(re.split(r"[^a-z0-9]+", clean_rx.lower()))
        for lay, hints in _LAY_SYMPTOM_HINTS.items():
            if lay in clean_rx.lower():
                for h in hints:
                    keywords.update(re.split(r"[^a-z0-9]+", h.lower()))
        keywords = {k for k in keywords if len(k) >= 3}

        for sq in search_queries[:3]:
            combined = combine_clauses([drug_clause or "", sq])
            rows = client.count_field("patient.reaction.reactionmeddrapt.exact", search=combined, limit=40)
            for r in rows:
                term_l = str(r["term"]).lower()
                if any(k in term_l for k in keywords):
                    candidates_map[r["term"]] = max(candidates_map.get(r["term"], 0), r["count"])
            if len(candidates_map) >= capped:
                break

        candidates = [
            {"term": t, "count": c}
            for t, c in sorted(candidates_map.items(), key=lambda kv: kv[1], reverse=True)[:capped]
        ]
        result["reaction"] = {
            "input": reaction,
            "scoped_to_drug": drug if drug_clause else None,
            "exact_match_count": exact_count,
            "exact_match_valid": exact_count > 0,
            "suggested_meddra_pts": candidates,
        }

    if indication and sanitize_term(indication):
        clean_ind = sanitize_term(indication).upper()
        exact_clause = f'patient.drug.drugindication.exact:"{quote(clean_ind, safe=" -/(),")}"'
        exact_search = combine_clauses([drug_clause or "", exact_clause])
        exact_count = client.count_total(exact_search)

        candidates_map = {}
        search_queries = _candidate_search_queries_for_text("patient.drug.drugindication", clean_ind)
        keywords = {k for k in re.split(r"[^a-z0-9]+", clean_ind.lower()) if len(k) >= 3}
        for sq in search_queries[:2]:
            combined = combine_clauses([drug_clause or "", sq])
            rows = client.count_field("patient.drug.drugindication.exact", search=combined, limit=30)
            for r in rows:
                term_l = str(r["term"]).lower()
                if any(k in term_l for k in keywords):
                    candidates_map[r["term"]] = max(candidates_map.get(r["term"], 0), r["count"])
            if len(candidates_map) >= capped:
                break

        candidates = [
            {"term": t, "count": c}
            for t, c in sorted(candidates_map.items(), key=lambda kv: kv[1], reverse=True)[:capped]
        ]
        result["indication"] = {
            "input": indication,
            "scoped_to_drug": drug if drug_clause else None,
            "exact_match_count": exact_count,
            "exact_match_valid": exact_count > 0,
            "suggested_indications": candidates,
        }

    return result


# Hard thresholds for broad-query protection (keeps LLM context fast and token-efficient)
BROAD_CASES_THRESHOLD = 5_000
BROAD_GLOBAL_THRESHOLD = 100_000
PREVIEW_MAX_ITEMS = 5
PREVIEW_FIELD_MAX_CHARS = 120


def _clip_preview_row(row: dict[str, Any]) -> dict[str, Any]:
    """Clip overly long string cells in LLM/UI preview rows while keeping full data intact in all_items."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, str) and len(v) > PREVIEW_FIELD_MAX_CHARS:
            out[k] = v[: PREVIEW_FIELD_MAX_CHARS - 1].rstrip() + "…"
        else:
            out[k] = v
    return out


def _build_narrowing_options(
    spec: CustomQuerySpec,
    total_matching: int,
    group_by: str | None,
) -> list[str]:
    """Generate concise, actionable ways to narrow an overly broad query."""
    opts: list[str] = []
    if not spec.drug and not spec.reactions:
        opts.append("Specify at least a target drug or adverse event term.")
    if not spec.date_from and not spec.date_to:
        opts.append("Restrict receive date window (e.g., 2024–2025 only).")
    if not spec.serious_only and not spec.serious_outcome:
        opts.append("Filter to serious reports only (or a specific outcome like hospitalization/death).")
    if not spec.reporter_qualifications:
        opts.append("Restrict reporter type to Healthcare Professionals (physician/pharmacist).")
    if not spec.country:
        opts.append("Filter to a specific country (e.g., US, JP).")
    if not group_by:
        opts.append(
            f"Switch from raw cases ({total_matching:,} matches) to an aggregated `group_by` view "
            "(e.g., by reaction, year, country, or indication)."
        )
    return opts[:4]


def _build_api_key_recommendation(
    client: OpenFDAClient,
    total_matching: int,
    group_by: str | None,
) -> dict[str, Any] | None:
    """Detect large raw-case queries running without an openFDA API key and return a concise setup guide."""
    if getattr(client, "api_key", None):
        return None
    if group_by or total_matching <= BROAD_CASES_THRESHOLD:
        return None
    est_pages = max(1, (total_matching + 999) // 1000)
    return {
        "recommended": True,
        "estimated_api_pages": est_pages,
        "reason": (
            f"This query matches {total_matching:,} records (~{est_pages:,} openFDA pages) and no openFDA API key is active. "
            "Without a key, openFDA limits requests to 40/min (1,000/day)."
        ),
        "setup_guide": [
            "Get a free API key in ~30s at https://open.fda.gov/apis/authentication/ (raises quota to 240 req/min & 120,000/day).",
            "Paste it into PVS-Open Web Companion -> Settings & Library -> openFDA API Key.",
        ],
        "fallback_without_key": (
            "If you prefer to proceed without an API key, confirm and PVS-Open will automatically switch to "
            "smooth paced mode (~1.55s/page) so full streaming export finishes cleanly without 429 truncation."
        ),
    }


def preflight_query(
    client: OpenFDAClient,
    spec: CustomQuerySpec,
    group_by: str | None = None,
) -> dict[str, Any]:
    """
    Lightweight, token-efficient pre-flight check before running a full FAERS query.
    Returns step-by-step condition funnel, bottleneck diagnostics, drug/term disambiguation,
    and a compact top-3 facet glimpse — WITHOUT dumping detailed results or saving a study.
    """
    s = spec.normalized()
    steps = build_custom_query_steps(s)
    funnel: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    running_clauses: list[str] = []
    bottleneck_step: str | None = None
    prev_count: int | None = None

    for st in steps:
        running_clauses.append(st["clause"])
        combined = combine_clauses(running_clauses)
        cnt = client.count_total(combined)
        entry = {
            "key": st["key"],
            "label": st["label"],
            "value": st["value_display"],
            "matching_reports": cnt,
            "is_zero_bottleneck": False,
        }
        if cnt == 0 and (prev_count is None or prev_count > 0):
            entry["is_zero_bottleneck"] = True
            bottleneck_step = st["key"]
            issues.append(
                {
                    "severity": "error",
                    "field": st["key"],
                    "message": f"Condition '{st['label']}: {st['value_display']}' dropped matching reports to 0.",
                }
            )
        funnel.append(entry)
        prev_count = cnt

    final_search = combine_clauses([st["clause"] for st in steps])
    final_count = funnel[-1]["matching_reports"] if funnel else client.count_total(None)

    # Term & drug disambiguation (only when relevant!)
    term_suggestions: dict[str, Any] = {}
    drug_scope_info: dict[str, Any] | None = None

    if s.drug:
        res_drug = resolve_terms(client, drug=s.drug, limit=6).get("drug")
        if res_drug:
            drug_scope_info = res_drug
            if res_drug.get("detected_as") == "not_found":
                issues.append(
                    {
                        "severity": "error",
                        "field": "drug",
                        "message": f"Drug '{s.drug}' matched 0 reports in FAERS. Check spelling or pick a suggested name.",
                    }
                )
            elif res_drug.get("scope_ambiguity") and s.drug_scope == "all":
                parent_gen = res_drug.get("parent_generic_name")
                parent_tot = res_drug.get("parent_generic_total")
                brand_tot = (res_drug.get("scope_counts") or {}).get("brand", 0)
                issues.append(
                    {
                        "severity": "clarify",
                        "field": "drug_scope",
                        "message": (
                            f"'{s.drug}' is a brand name ({brand_tot:,} reports). Its generic ingredient "
                            f"'{parent_gen}' has {parent_tot:,} total reports across multiple brands. "
                            "Confirm whether to query only this brand or the entire generic ingredient."
                        ),
                    }
                )

    # Check each reaction term individually if reactions caused a zero-hit or have 0 count
    if s.reactions:
        drug_only_clause = _build_scoped_drug_clause(s.drug, s.drug_scope) if s.drug else ""
        for rx in s.reactions:
            rx_clause = f'patient.reaction.reactionmeddrapt.exact:"{quote(rx, safe=" -/(),")}"'
            rx_cnt = client.count_total(combine_clauses([drug_only_clause, rx_clause]))
            if rx_cnt == 0:
                resolved = resolve_terms(client, drug=s.drug, reaction=rx, limit=6).get("reaction")
                term_suggestions[f"reaction:{rx}"] = resolved
                issues.append(
                    {
                        "severity": "error",
                        "field": "reactions",
                        "message": f"Reaction term '{rx}' has 0 exact matches in FAERS MedDRA PTs. Present the suggested standard MedDRA PTs for user selection.",
                    }
                )

    if s.indication:
        drug_only_clause = _build_scoped_drug_clause(s.drug, s.drug_scope) if s.drug else ""
        ind_clause = f'patient.drug.drugindication.exact:"{quote(s.indication.upper(), safe=" -/(),")}"'
        ind_cnt = client.count_total(combine_clauses([drug_only_clause, ind_clause]))
        if ind_cnt == 0:
            resolved = resolve_terms(client, drug=s.drug, indication=s.indication, limit=6).get("indication")
            term_suggestions[f"indication:{s.indication}"] = resolved
            issues.append(
                {
                    "severity": "error",
                    "field": "indication",
                    "message": f"Indication '{s.indication}' has 0 exact matches. Present the suggested standard FAERS indications for user selection.",
                }
            )

    # Compact top-3 facet glimpse when final_count > 0 so AI can offer smart refinements
    facet_glimpse: dict[str, Any] = {}
    if final_count > 0:
        if final_count < 20:
            issues.append(
                {
                    "severity": "warning",
                    "field": "sample_size",
                    "message": f"Only {final_count} matching reports remain after all filters. Consider relaxing one filter if a broader view is desired.",
                }
            )
        if not s.reporter_qualifications:
            rep_raw = client.count_field("primarysource.qualification", search=final_search, limit=5)
            rep_top = [
                {"label": QUALIFICATION_MAP.get(str(r["term"]), str(r["term"])), "code": str(r["term"]), "count": r["count"]}
                for r in rep_raw[:3]
            ]
            facet_glimpse["top_reporters"] = rep_top
            consumer_cnt = next((r["count"] for r in rep_raw if str(r["term"]) == "5"), 0)
            if final_count > 0 and (consumer_cnt / final_count) >= 0.55:
                pct = round(consumer_cnt / final_count * 100, 1)
                issues.append(
                    {
                        "severity": "clarify",
                        "field": "reporter",
                        "message": f"{pct}% of matching reports are Consumer/Non-HP reports. Ask if the user wants to keep all reporters or restrict to Healthcare Professionals (Physician/Pharmacist).",
                    }
                )
        if not s.indication:
            ind_raw = client.count_field("patient.drug.drugindication.exact", search=final_search, limit=3)
            if ind_raw:
                facet_glimpse["top_indications"] = ind_raw
        if not s.country:
            ctry_raw = client.count_field("occurcountry.exact", search=final_search, limit=3)
            if ctry_raw:
                facet_glimpse["top_countries"] = ctry_raw

    has_error = any(i["severity"] == "error" for i in issues)
    has_clarify = any(i["severity"] == "clarify" for i in issues)
    is_unanchored = not s.drug and not s.reactions
    is_too_broad = (
        final_count > 0
        and (
            is_unanchored
            or (not group_by and final_count > BROAD_CASES_THRESHOLD)
            or final_count > BROAD_GLOBAL_THRESHOLD
        )
    )
    narrowing_options = _build_narrowing_options(s, final_count, group_by) if is_too_broad else []
    if is_too_broad:
        issues.append(
            {
                "severity": "too_broad",
                "field": "scope",
                "message": (
                    f"Paused before full fetch ({final_count:,} matching reports) to protect response speed, "
                    "readability, and AI token budget. Recommend narrowing filters or switching to a `group_by` summary. "
                    "If the user still wants to proceed as-is, ask for explicit confirmation before overriding."
                ),
            }
        )

    if final_count == 0 or has_error:
        status = "zero_hit_error"
    elif is_too_broad:
        status = "too_broad"
    elif has_clarify:
        status = "needs_confirmation"
    else:
        status = "ready"

    api_url = _build_public_api_url(final_search, group_by=group_by, limit=100)
    plain_explanation = build_plain_explanation(steps, group_by=group_by)

    # Keep pre-flight payload ultra-compact to minimize LLM token overhead
    compact_payload: dict[str, Any] = {
        "status": status,
        "final_matching_reports": final_count,
        "plain_explanation": plain_explanation,
        "api_url": api_url,
        "condition_funnel": funnel,
        "issues": issues,
        "draft_spec": {k: v for k, v in s.to_dict().items() if v not in (None, False, [])},
        "ai_guidance": (
            "PRE-FLIGHT PHASE — DO NOT DUMP DETAILED RESULTS YET. "
            "Present a concise 3-6 bullet confirmation summary showing: (1) current matching count & any zero-hit/too-broad issues, "
            "(2) suggested standard MedDRA PTs or drug scope options if ambiguous, and (3) narrowing options if too broad. "
            "Wait for the user to confirm the exact scope before calling `openfda_run_query` or analytical tools."
        ),
    }
    if bottleneck_step:
        compact_payload["bottleneck_step"] = bottleneck_step
    if drug_scope_info:
        # Cap sibling brands to 4 for token efficiency
        dsi = dict(drug_scope_info)
        if "sibling_brands" in dsi:
            dsi["sibling_brands"] = dsi["sibling_brands"][:4]
        if "top_brands" in dsi:
            dsi["top_brands"] = dsi["top_brands"][:4]
        compact_payload["drug_scope_info"] = dsi
    if term_suggestions:
        compact_payload["term_suggestions"] = term_suggestions
    if facet_glimpse:
        compact_payload["facet_glimpse"] = facet_glimpse
    if narrowing_options:
        compact_payload["narrowing_options"] = narrowing_options
    api_key_rec = _build_api_key_recommendation(client, final_count, group_by)
    if api_key_rec:
        compact_payload["api_key_recommendation"] = api_key_rec
    if group_by:
        compact_payload["group_by"] = group_by
    return compact_payload


def _build_public_api_url(
    search: str,
    group_by: str | None = None,
    limit: int = 100,
) -> str:
    params: list[str] = []
    if search:
        params.append(f"search={search}")
    if group_by and group_by in GROUP_BY_FIELDS:
        field_name, _ = GROUP_BY_FIELDS[group_by]
        params.append(f"count={field_name}")
        if field_name != "receivedate":
            params.append(f"limit={min(max(1, limit), 1000)}")
    else:
        params.append(f"limit={min(max(1, limit), 100)}")
    return f"{OPENFDA_EVENT_URL}?{'&'.join(params)}" if params else OPENFDA_EVENT_URL


def _flatten_case_record(rec: dict[str, Any]) -> dict[str, Any]:
    patient = rec.get("patient") or {}
    drugs = patient.get("drug") or []
    reactions = patient.get("reaction") or []

    suspect_drugs: list[str] = []
    indications: list[str] = []
    for d in drugs:
        if not isinstance(d, dict):
            continue
        name = str(d.get("medicinalproduct") or "").strip()
        if str(d.get("drugcharacterization") or "") == "1" and name and name not in suspect_drugs:
            suspect_drugs.append(name)
        ind = str(d.get("drugindication") or "").strip()
        if ind and ind not in indications:
            indications.append(ind)

    rx_pts = [str(r.get("reactionmeddrapt") or "").strip() for r in reactions if isinstance(r, dict) and r.get("reactionmeddrapt")]

    outcomes: list[str] = []
    for flag, label in [
        ("seriousnessdeath", "Death"),
        ("seriousnesshospitalization", "Hospitalization"),
        ("seriousnesslifethreatening", "Life-Threatening"),
        ("seriousnessdisabling", "Disability"),
        ("seriousnesscongenitalanomali", "Congenital Anomaly"),
        ("seriousnessother", "Other Serious"),
    ]:
        if str(rec.get(flag) or "") == "1":
            outcomes.append(label)

    ps = rec.get("primarysource") or {}
    qual_code = str(ps.get("qualification") or "")
    sex_code = str(patient.get("patientsex") or "")
    age_val = patient.get("patientonsetage")
    age_unit_map = {"800": "decades", "801": "yr", "802": "mo", "803": "wk", "804": "d", "805": "hr"}
    age_unit = age_unit_map.get(str(patient.get("patientonsetageunit") or ""), "")
    age_str = f"{age_val} {age_unit}".strip() if age_val is not None else AGE_GROUP_MAP.get(str(patient.get("patientagegroup") or ""), "Unknown")

    return {
        "safetyreportid": str(rec.get("safetyreportid") or ""),
        "receivedate": str(rec.get("receivedate") or ""),
        "country": str(rec.get("occurcountry") or ""),
        "serious": "Yes" if str(rec.get("serious") or "") == "1" else "No",
        "outcomes": "; ".join(outcomes) or ("Non-serious" if str(rec.get("serious") or "") != "1" else "Serious (unspecified)"),
        "sex": SEX_MAP.get(sex_code, "Unknown"),
        "age": age_str or "Unknown",
        "reporter": QUALIFICATION_MAP.get(qual_code, "Unknown"),
        "suspect_drugs": "; ".join(suspect_drugs[:5]),
        "reactions": "; ".join(rx_pts[:6]),
        "indications": "; ".join(indications[:3]),
    }


def run_custom_query(
    client: OpenFDAClient,
    spec: CustomQuerySpec,
    group_by: str | None = None,
    max_items: int = 100,
    confirmed_broad: bool = False,
) -> dict[str, Any]:
    """
    Execute a user-confirmed FAERS query and return:
    - plain_explanation & filter_pills
    - exact reproducible openFDA API URL
    - preview_items (strictly capped at <= 5 clipped items)
    - all_items (full fetched dataset for CSV/JSON download)

    Hard Broad-Query Brake:
    If the query is unanchored (no drug and no reaction) OR requests raw cases (group_by=None)
    on > 5,000 matching reports and `confirmed_broad` is False, blocks raw fetching and returns
    a compact `status="blocked_too_broad"` response with narrowing options.
    """
    s = spec.normalized()
    steps = build_custom_query_steps(s)
    search = combine_clauses([st["clause"] for st in steps])
    gb = group_by.strip().lower() if group_by else None
    if gb in {"", "cases", "none"}:
        gb = None
    if gb and gb not in GROUP_BY_FIELDS:
        raise ValueError(f"Unsupported group_by '{gb}'. Supported: {', '.join(GROUP_BY_FIELDS.keys())}, or None for cases.")

    capped = min(max(1, max_items), 1000)
    total_matching = client.count_total(search or None)
    api_url = _build_public_api_url(search, group_by=gb, limit=capped)
    plain_explanation = build_plain_explanation(steps, group_by=gb)

    # Hard brake against vague or massive raw-case queries unless explicitly confirmed
    is_unanchored = not s.drug and not s.reactions
    if not confirmed_broad and (
        is_unanchored or (gb is None and total_matching > BROAD_CASES_THRESHOLD)
    ):
        reason = (
            f"This query has no specific drug or adverse event filter and matches {total_matching:,} FAERS reports."
            if is_unanchored
            else f"This query matches {total_matching:,} FAERS reports (above the {BROAD_CASES_THRESHOLD:,}-record raw-case guardrail)."
        )
        block_reason = (
            f"{reason} PVS-Open paused automatically to avoid slow responses, noisy output, and unnecessary AI token consumption."
        )
        override_option = (
            f"If you still want to proceed without narrowing, reply to confirm and I will override this guardrail "
            f"(previewing 5 items in chat, with full {total_matching:,}-row streaming CSV/JSON download)."
        )
        blocked_payload: dict[str, Any] = {
            "status": "blocked_too_broad",
            "study_type": "custom_query",
            "plain_explanation": plain_explanation,
            "api_url": api_url,
            "total_matching_reports": total_matching,
            "block_reason": block_reason,
            "narrowing_options": _build_narrowing_options(s, total_matching, gb),
            "override_option": override_option,
            "ai_guidance": (
                "EXECUTION PAUSED BY BROAD-QUERY GUARDRAIL. "
                "1) Clearly tell the user `block_reason` so they understand WHY it was paused (speed, readability, token budget). "
                "2) If `api_key_recommendation` is present, show the free API key guide first so large downloads run 6x faster without pacing. "
                "3) Offer `narrowing_options` (narrow filters or switch to `group_by`). "
                "4) Clearly mention `override_option` (and that without a key, smooth pacing will be used if they insist). "
                "5) NEVER set `confirmed_broad=True` silently on your own — ONLY re-call `openfda_run_query(..., confirmed_broad=True)` "
                "AFTER the user explicitly confirms they want to override."
            ),
        }
        api_key_rec = _build_api_key_recommendation(client, total_matching, gb)
        if api_key_rec:
            blocked_payload["api_key_recommendation"] = api_key_rec
        return blocked_payload

    filter_pills = [{"label": st["label"], "value": st["value_display"]} for st in steps]

    if gb:
        field_name, gb_label = GROUP_BY_FIELDS[gb]
        raw_rows = client.count_field(field_name, search=search or None, limit=None if gb == "year" else capped)
        all_items: list[dict[str, Any]] = []
        if gb == "year":
            by_year: dict[str, int] = defaultdict(int)
            for r in raw_rows:
                yr = str(r["term"])[:4]
                if yr.isdigit():
                    by_year[yr] += int(r["count"])
            for yr in sorted(by_year.keys(), reverse=True)[:capped]:
                cnt = by_year[yr]
                share = round(cnt / total_matching * 100, 2) if total_matching > 0 else 0.0
                all_items.append({"term": yr, "count": cnt, "share_pct": share})
        else:
            label_map = {"reporter": QUALIFICATION_MAP, "sex": SEX_MAP, "age_group": AGE_GROUP_MAP}.get(gb)
            for r in raw_rows[:capped]:
                raw_term = str(r["term"])
                display_term = label_map.get(raw_term, raw_term) if label_map else raw_term
                cnt = int(r["count"])
                share = round(cnt / total_matching * 100, 2) if total_matching > 0 else 0.0
                all_items.append({"term": display_term, "count": cnt, "share_pct": share})

        mode = "aggregate"
        columns = [
            {"key": "term", "label": gb_label},
            {"key": "count", "label": "Reports"},
            {"key": "share_pct", "label": "Share (%)"},
        ]
    else:
        # Preview-first architecture: fetch only 5 preview records now (<1s, tiny DB footprint).
        # Full 100% untruncated dataset is streamed on-demand when the user downloads CSV/JSON!
        fetched = client.fetch_events(
            search or "receivedate:[20040101+TO+20991231]",
            max_records=PREVIEW_MAX_ITEMS,
        )
        total_matching = fetched["total"]
        all_items = [_flatten_case_record(r) for r in fetched["results"]]
        mode = "cases"
        columns = [
            {"key": "safetyreportid", "label": "Report ID"},
            {"key": "receivedate", "label": "Receive Date"},
            {"key": "country", "label": "Country"},
            {"key": "sex", "label": "Sex"},
            {"key": "age", "label": "Age"},
            {"key": "reporter", "label": "Reporter"},
            {"key": "outcomes", "label": "Outcomes"},
            {"key": "reactions", "label": "Reactions"},
        ]

    preview_items = [_clip_preview_row(row) for row in all_items[:PREVIEW_MAX_ITEMS]]

    return {
        "status": "ok",
        "study_type": "custom_query",
        "mode": mode,
        "group_by": gb,
        "query_spec": s.to_dict(),
        "filter_pills": filter_pills,
        "plain_explanation": plain_explanation,
        "api_url": api_url,
        "search_expression": search,
        "totals": {
            "total_matching_reports": total_matching,
            "fetched_items": total_matching if mode == "cases" else len(all_items),
            "preview_count": len(preview_items),
            "streaming_full_export": mode == "cases",
        },
        "columns": columns,
        "preview_items": preview_items,
        "all_items": all_items,
        "public_data_notice": PUBLIC_DATA_NOTICE,
    }


_CASE_CSV_HEADERS = [
    "safetyreportid",
    "receivedate",
    "country",
    "serious",
    "outcomes",
    "sex",
    "age",
    "reporter",
    "suspect_drugs",
    "reactions",
    "indications",
]


def stream_custom_query_csv(
    client: OpenFDAClient,
    study: dict[str, Any],
    max_records: int | None = None,
) -> Iterator[str]:
    """
    Stream matching records for a `custom_query` study as CSV chunks.
    - Aggregate mode: yields all aggregated buckets immediately.
    - Cases mode: streams matching FAERS records via `client.iter_all_events` (limit=1000 + date sharding + smooth pacing).
    """
    payload = study.get("payload") or {}
    mode = payload.get("mode")

    if mode != "cases":
        all_items = payload.get("all_items") or []
        buf = io.StringIO()
        writer = csv.writer(buf)
        if all_items and isinstance(all_items[0], dict):
            headers = list(all_items[0].keys())
            writer.writerow(headers)
            for row in all_items:
                writer.writerow([row.get(h, "") for h in headers])
        else:
            writer.writerow(["Message"])
            writer.writerow(["No matching records found."])
        yield buf.getvalue()
        return

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(_CASE_CSV_HEADERS)
    yield buf.getvalue()

    qspec = payload.get("query_spec") or {}
    search = payload.get("search_expression") or ""
    streamed = 0
    try:
        for raw_rec in client.iter_all_events(
            search or None,
            date_from=qspec.get("date_from"),
            date_to=qspec.get("date_to"),
            max_records=max_records,
        ):
            flat = _flatten_case_record(raw_rec)
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow([flat.get(h, "") for h in _CASE_CSV_HEADERS])
            streamed += 1
            yield buf.getvalue()
    except Exception as exc:
        buf = io.StringIO()
        writer = csv.writer(buf)
        warn_row = [""] * len(_CASE_CSV_HEADERS)
        warn_row[0] = "DOWNLOAD_INCOMPLETE"
        if len(warn_row) > 1:
            warn_row[-1] = f"Stream interrupted after {streamed} rows: {exc}"
        writer.writerow(warn_row)
        yield buf.getvalue()


def stream_custom_query_json(
    client: OpenFDAClient,
    study: dict[str, Any],
    max_records: int | None = None,
) -> Iterator[str]:
    """
    Stream matching records for a `custom_query` study as valid JSON.
    """
    payload = study.get("payload") or {}
    mode = payload.get("mode")

    meta_header = {
        "study_id": study.get("id"),
        "title": study.get("title"),
        "created_at": study.get("created_at"),
        "plain_explanation": payload.get("plain_explanation"),
        "api_url": payload.get("api_url"),
        "query_spec": payload.get("query_spec"),
        "totals": payload.get("totals"),
        "public_data_notice": PUBLIC_DATA_NOTICE,
    }

    if mode != "cases":
        meta_header["items"] = payload.get("all_items") or []
        yield json.dumps(meta_header, indent=2, ensure_ascii=False)
        return

    # Stream valid JSON object with an "items" array
    prefix = json.dumps(meta_header, indent=2, ensure_ascii=False)
    # Strip closing "}" to append ",\n  \"items\": [\n"
    yield prefix[:-1].rstrip() + ',\n  "items": [\n'

    qspec = payload.get("query_spec") or {}
    search = payload.get("search_expression") or ""
    first = True
    streamed = 0
    stream_error: str | None = None
    try:
        for raw_rec in client.iter_all_events(
            search or None,
            date_from=qspec.get("date_from"),
            date_to=qspec.get("date_to"),
            max_records=max_records,
        ):
            flat = _flatten_case_record(raw_rec)
            item_json = "    " + json.dumps(flat, ensure_ascii=False)
            streamed += 1
            if first:
                yield item_json
                first = False
            else:
                yield ",\n" + item_json
    except Exception as exc:
        stream_error = f"Stream interrupted after {streamed} rows: {exc}"

    if stream_error:
        yield f'\n  ],\n  "download_complete": false,\n  "download_error": {json.dumps(stream_error, ensure_ascii=False)}\n}}\n'
    else:
        yield '\n  ],\n  "download_complete": true\n}\n'
