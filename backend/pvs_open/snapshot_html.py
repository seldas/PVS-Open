"""Self-contained interactive single-file HTML snapshot exporter for PVS-Open."""

from __future__ import annotations

import html
import json
from typing import Any

from pvs_open.openfda_client import PUBLIC_DATA_NOTICE


def _conservative_signal_label(strength: str | None) -> tuple[str, str]:
    if strength == "Strong":
        return ("Elevated Reporting Pattern", "pill-rose")
    if strength == "Moderate":
        return ("Moderately Elevated Pattern", "pill-amber")
    return ("Within Background Range", "pill-emerald")


def _conservative_label_badge(status: str | None) -> tuple[str, str]:
    if status == "BOXED_WARNING":
        return ("Boxed Warning in FDA Label", "pill-amber")
    if status and status.startswith("LABELED"):
        return ("Mentioned in FDA Label", "pill-emerald")
    if status == "UNLABELED":
        return ("Not Directly Matched in Label Text", "pill-rose")
    return ("Label Text Unavailable", "pill-cyan")


def _build_screens_html(study: dict[str, Any]) -> list[str]:
    stype = study.get("study_type", "")
    payload = study.get("payload") or {}
    drug = html.escape(str(study.get("drug") or "Unknown Drug"))
    event_pt = html.escape(str(study.get("event_pt") or "All Events"))
    created_at = html.escape(str(study.get("created_at") or ""))
    study_id = html.escape(str(study.get("id") or ""))

    screens: list[str] = []

    if stype == "disproportionality":
        ov = payload.get("overall") or {}
        c = ov.get("contingency") or {}
        lc = payload.get("label_check") or {}
        sig_text, sig_cls = _conservative_signal_label(ov.get("signal_strength"))
        lbl_text, lbl_cls = _conservative_label_badge(lc.get("labeled_status"))
        ror = ov.get("ror")
        ci = ov.get("ror_ci_95") or [None, None]

        screens.append(
            f"""
            <div class="badges">
              <span class="pill {sig_cls}">{sig_text}</span>
              <span class="pill {lbl_cls}">{lbl_text}</span>
            </div>
            <div class="kicker">{drug}</div>
            <h1 class="display-title">{event_pt}</h1>
            <p class="lead">Public openFDA FAERS reporting snapshot across {int(c.get('N') or 0):,} structured reports.</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        screens.append(
            f"""
            <div class="kicker">Reporting Ratio (ROR)</div>
            <div class="display-giant">{f'{ror}x' if ror is not None else '—'}</div>
            <p class="lead">95% CI: {ci[0]} – {ci[1]} · Observed {int(c.get('a') or 0):,} vs Expected {ov.get('expected', '—')} reports.</p>
            <p class="caveat">Higher reporting ratio reflects spontaneous reporting frequency, not proven causation or incidence rate.</p>
            """
        )
        screens.append(
            f"""
            <div class="kicker">Key Statistical Metrics</div>
            <div class="trio">
              <div class="trio-card"><div class="trio-num">{int(c.get('a') or 0):,}</div><div class="trio-lbl">Matched Reports</div></div>
              <div class="trio-card"><div class="trio-num">{ov.get('ic025', '—')}</div><div class="trio-lbl">WHO IC025</div></div>
              <div class="trio-card"><div class="trio-num">{ov.get('prr', '—')}</div><div class="trio-lbl">PRR Score</div></div>
            </div>
            """
        )
        snippets = lc.get("snippets") or []
        quote = (
            f'<div class="quote"><strong>{html.escape(str(snippets[0]["section"]))}:</strong> …{html.escape(str(snippets[0]["excerpt"]))}…</div>'
            if snippets
            else '<p class="lead">No exact text match found in the sampled FDA SPL product label sections.</p>'
        )
        screens.append(
            f"""
            <div class="kicker">FDA Product Label Context</div>
            <span class="pill {lbl_cls}">{lbl_text}</span>
            {quote}
            """
        )

    elif stype == "signal_screening":
        totals = payload.get("totals") or {}
        signals = (payload.get("signals") or [])[:6]
        screens.append(
            f"""
            <span class="pill pill-cyan">Public Reporting Overview</span>
            <h1 class="display-title">{drug}</h1>
            <div class="display-giant">{int(totals.get('positive_signals') or 0)}</div>
            <p class="lead">elevated reporting patterns observed among top {int(totals.get('screened_pts') or 0)} MedDRA terms. Scroll to view one event per screen.</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        for idx, s in enumerate(signals, 1):
            sig_text, sig_cls = _conservative_signal_label(s.get("signal_strength"))
            lbl_text, lbl_cls = _conservative_label_badge(s.get("labeled_status"))
            screens.append(
                f"""
                <div class="badges">
                  <span class="pill {sig_cls}">{sig_text}</span>
                  <span class="pill {lbl_cls}">{lbl_text}</span>
                </div>
                <div class="kicker">Pattern {idx} of {len(signals)}</div>
                <h2 class="display-title" style="font-size:clamp(28px,4.5vw,46px)">{html.escape(str(s.get('event_pt')))}</h2>
                <div class="display-giant">{s.get('ror', '—')}x</div>
                <p class="lead">{int(s.get('case_count') or 0):,} spontaneous reports · IC025 = {s.get('ic025', '—')}</p>
                """
            )

    elif stype == "drug_exploration":
        totals = payload.get("totals") or {}
        screens.append(
            f"""
            <span class="pill pill-cyan">Public FAERS Pulse</span>
            <div class="kicker">{drug}</div>
            <div class="display-giant">{int(totals.get('total_reports') or 0):,}</div>
            <p class="lead">spontaneous FAERS reports · {totals.get('serious_pct', 0)}% marked serious · {int(totals.get('fatal_reports') or 0):,} fatal outcomes reported.</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        for heading, items, key in [
            ("Top 5 Reported Events", (payload.get("top_reactions") or [])[:5], "term"),
            ("Top 5 Reporting Countries", (payload.get("top_countries") or [])[:5], "term"),
        ]:
            max_v = max([1] + [int(x.get("count") or 0) for x in items])
            bars = "".join(
                f'<div class="bar-row"><div class="bar-head"><span>{html.escape(str(x.get(key)))}</span><span>{int(x.get("count") or 0):,}</span></div>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{max(5, round(int(x.get("count") or 0) / max_v * 100))}%"></div></div></div>'
                for x in items
            )
            screens.append(
                f'<div class="kicker">{drug}</div><h2 class="display-title" style="font-size:clamp(26px,4vw,42px)">{heading}</h2><div class="bars-box">{bars}</div>'
            )

    elif stype == "emerging_signals":
        totals = payload.get("totals") or {}
        prov = payload.get("provenance") or {}
        wins = prov.get("windows") or {}
        rw = wins.get("recent") or {}
        pw = wins.get("prior") or {}
        lbl_src = prov.get("label_source") or {}
        urls = prov.get("verifiable_urls") or {}

        screens.append(
            f"""
            <span class="pill pill-cyan">Emerging AE Radar</span>
            <div class="kicker">{html.escape(str(rw.get('from','')))}..{html.escape(str(rw.get('to','')))} vs {html.escape(str(pw.get('from','')))}..{html.escape(str(pw.get('to','')))}</div>
            <h1 class="display-title">{drug}</h1>
            <div class="trio">
              <div class="trio-card"><div class="trio-num">{int(totals.get('newly_emerging_count') or 0)}</div><div class="trio-lbl">Newly Emerging</div></div>
              <div class="trio-card"><div class="trio-num">{int(totals.get('surging_count') or 0)}</div><div class="trio-lbl">Surging Share</div></div>
              <div class="trio-card"><div class="trio-num">{int(totals.get('unmatched_label_count') or 0)}</div><div class="trio-lbl">Unmatched in Label</div></div>
            </div>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        surging = (payload.get("surging_events") or [])[:5]
        if surging:
            max_s = max([1] + [int(x.get("recent_count") or 0) for x in surging])
            bar_chunks: list[str] = []
            for x in surging:
                sr = x.get("share_ratio")
                sr_txt = f"{sr}x share" if sr is not None else "New in Top 100"
                rc = int(x.get("recent_count") or 0)
                bar_chunks.append(
                    f'<div class="bar-row"><div class="bar-head"><span>{html.escape(str(x.get("event_pt")))}</span>'
                    f'<span>{rc:,} ({sr_txt})</span></div>'
                    f'<div class="bar-track"><div class="bar-fill" style="width:{max(5, round(rc / max_s * 100))}%"></div></div></div>'
                )
            bars = "".join(bar_chunks)
            screens.append(f'<div class="kicker">{drug}</div><h2 class="display-title" style="font-size:clamp(26px,4vw,42px)">Surging Reporting Share</h2><div class="bars-box">{bars}</div>')

        unmatched = (payload.get("unmatched_events") or [])[:5]
        if unmatched:
            max_u = max([1] + [int(x.get("recent_count") or 0) for x in unmatched])
            bars_u = "".join(
                f'<div class="bar-row"><div class="bar-head"><span>{html.escape(str(x.get("event_pt")))}</span>'
                f'<span>{int(x.get("recent_count") or 0):,} · ROR {x.get("recent_ror","—")}x</span></div>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{max(5, round(int(x.get("recent_count") or 0) / max_u * 100))}%"></div></div></div>'
                for x in unmatched
            )
            screens.append(f'<div class="kicker">{drug}</div><h2 class="display-title" style="font-size:clamp(26px,4vw,42px)">Not Directly Matched in Label</h2><div class="bars-box">{bars_u}</div>')

        spl_info = (
            f"FDA SPL Reference: {html.escape(str(lbl_src.get('brand_name') or lbl_src.get('generic_name') or drug))} · set_id: {html.escape(str(lbl_src.get('set_id') or 'N/A'))} · effective: {html.escape(str(lbl_src.get('effective_time') or 'N/A'))}"
            if lbl_src
            else "FDA SPL label reference unavailable."
        )
        links = " · ".join(
            f'<a href="{html.escape(str(u))}" target="_blank" rel="noreferrer" style="color:#4f46e5;font-weight:600">{html.escape(label)}</a>'
            for label, u in [
                ("Verify Recent FAERS JSON ↗", urls.get("recent_top_events")),
                ("Verify Prior Baseline JSON ↗", urls.get("prior_top_events")),
                ("Verify FDA SPL Label JSON ↗", urls.get("fda_label_spl")),
            ]
            if u
        )
        screens.append(
            f'<div class="kicker">100% Verifiable Data Provenance</div><div class="quote">{spl_info}<br/><br/>{links}</div>'
        )

    elif stype == "event_exploration":
        totals = payload.get("totals") or {}
        screens.append(
            f"""
            <span class="pill pill-cyan">Event Pulse</span>
            <div class="kicker">Adverse Event Overview</div>
            <h1 class="display-title">{event_pt}</h1>
            <div class="display-giant">{int(totals.get('total_reports') or 0):,}</div>
            <p class="lead">spontaneous FAERS reports · {totals.get('serious_pct', 0)}% marked serious · {int(totals.get('fatal_reports') or 0):,} fatal outcomes reported.</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        for heading, items, key in [
            ("Top 5 Co-Reported Medications", (payload.get("top_drugs") or [])[:5], "term"),
            ("Top 5 Reporting Countries", (payload.get("top_countries") or [])[:5], "term"),
        ]:
            max_v = max([1] + [int(x.get("count") or 0) for x in items])
            bars = "".join(
                f'<div class="bar-row"><div class="bar-head"><span>{html.escape(str(x.get(key)))}</span><span>{int(x.get("count") or 0):,}</span></div>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{max(5, round(int(x.get("count") or 0) / max_v * 100))}%"></div></div></div>'
                for x in items
            )
            screens.append(
                f'<div class="kicker">{event_pt}</div><h2 class="display-title" style="font-size:clamp(26px,4vw,42px)">{heading}</h2><div class="bars-box">{bars}</div>'
            )

    elif stype == "drug_comparison":
        da = html.escape(str(payload.get("drug_a") or "Drug A"))
        db = html.escape(str(payload.get("drug_b") or "Drug B"))
        comp = payload.get("comparison") or {}
        ra = payload.get("result_a") or {}
        rb = payload.get("result_b") or {}
        ova = ra.get("overall") or {}
        ovb = rb.get("overall") or {}
        lbl_a_txt, lbl_a_cls = _conservative_label_badge(comp.get("label_a"))
        lbl_b_txt, lbl_b_cls = _conservative_label_badge(comp.get("label_b"))
        headline = (
            f"{comp.get('higher_multiplier')}x higher reporting ratio in {html.escape(str(comp.get('higher_drug')))}"
            if comp.get("higher_drug") and comp.get("higher_multiplier")
            else "Head-to-head public openFDA reporting comparison"
        )
        screens.append(
            f"""
            <span class="pill pill-cyan">Head-to-Head Comparison</span>
            <div class="kicker">{da} vs. {db}</div>
            <h1 class="display-title">{event_pt}</h1>
            <p class="lead">{headline}.</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        screens.append(
            f"""
            <div class="kicker">Reporting Odds Ratio (ROR)</div>
            <div class="trio">
              <div class="trio-card"><div class="trio-lbl">{da}</div><div class="trio-num">{ova.get('ror', '—')}x</div><div class="trio-lbl">{int(comp.get('cases_a') or 0):,} reports · IC025 {ova.get('ic025', '—')}</div></div>
              <div class="trio-card"><div class="trio-lbl">{db}</div><div class="trio-num">{ovb.get('ror', '—')}x</div><div class="trio-lbl">{int(comp.get('cases_b') or 0):,} reports · IC025 {ovb.get('ic025', '—')}</div></div>
            </div>
            <p class="caveat">Differences reflect spontaneous reporting patterns and may be influenced by under-reporting, channeling, or media attention.</p>
            """
        )
        screens.append(
            f"""
            <div class="kicker">FDA Product Label Context</div>
            <div class="trio">
              <div class="trio-card"><div class="trio-lbl" style="margin-bottom:10px">{da}</div><span class="pill {lbl_a_cls}">{lbl_a_txt}</span></div>
              <div class="trio-card"><div class="trio-lbl" style="margin-bottom:10px">{db}</div><span class="pill {lbl_b_cls}">{lbl_b_txt}</span></div>
            </div>
            """
        )

    elif stype == "temporal_diff":
        diff = payload.get("diff") or {}
        base_dt = html.escape(str(payload.get("baseline_created_at") or ""))[:10]
        cur_dt = created_at[:10]
        delta_cases = diff.get("delta_cases")
        delta_ror = diff.get("delta_ror")
        sign_c = "+" if isinstance(delta_cases, (int, float)) and delta_cases > 0 else ""
        sign_r = "+" if isinstance(delta_ror, (int, float)) and delta_ror > 0 else ""
        screens.append(
            f"""
            <span class="pill pill-cyan">Longitudinal Snapshot Diff</span>
            <div class="kicker">{drug} → {event_pt}</div>
            <h1 class="display-title">{base_dt} → {cur_dt}</h1>
            <p class="lead">Comparing saved baseline snapshot against live openFDA FAERS data using identical query filters.</p>
            """
        )
        screens.append(
            f"""
            <div class="kicker">Observed Changes</div>
            <div class="trio">
              <div class="trio-card"><div class="trio-num">{sign_c}{delta_cases if delta_cases is not None else '—'}</div><div class="trio-lbl">Δ Reports</div></div>
              <div class="trio-card"><div class="trio-num">{sign_r}{delta_ror if delta_ror is not None else '—'}</div><div class="trio-lbl">Δ ROR</div></div>
              <div class="trio-card"><div class="trio-num">{'Changed' if diff.get('label_changed') else 'Unchanged'}</div><div class="trio-lbl">FDA Label Status</div></div>
            </div>
            <p class="lead">Baseline: {diff.get('baseline_cases', '—')} reports (ROR {diff.get('baseline_ror', '—')}x) → Current: {diff.get('current_cases', '—')} reports (ROR {diff.get('current_ror', '—')}x).</p>
            """
        )

    elif stype == "custom_query":
        totals = payload.get("totals") or {}
        plain = html.escape(str(payload.get("plain_explanation") or "Custom openFDA FAERS query."))
        api_url = str(payload.get("api_url") or "")
        cols = payload.get("columns") or []
        preview = (payload.get("preview_items") or [])[:5]
        th_html = "".join(f"<th style='text-align:left;padding:6px 8px;border-bottom:1px solid #cbd5e1;font-size:11px;text-transform:uppercase;color:#64748b'>{html.escape(str(c.get('label', '')))}</th>" for c in cols)
        rows_html = "".join(
            "<tr>" + "".join(
                f"<td style='padding:6px 8px;border-bottom:1px solid #e2e8f0;font-size:12.5px'>{html.escape(str(row.get(c.get('key', ''), '—')))}</td>"
                for c in cols
            ) + "</tr>"
            for row in preview
        )
        table_block = (
            f"<div style='width:100%;overflow-x:auto'><table style='width:100%;border-collapse:collapse'><thead><tr>{th_html}</tr></thead><tbody>{rows_html}</tbody></table></div>"
            if preview and cols
            else "<p class='caveat'>No matching records returned.</p>"
        )
        url_block = (
            f"<div style='margin-top:10px;font-size:11.5px;word-break:break-all'><a href='{html.escape(api_url)}' target='_blank' style='color:#4f46e5'>{html.escape(api_url)}</a></div>"
            if api_url
            else ""
        )
        screens.append(
            f"""
            <span class="pill pill-cyan">Confirmed openFDA Query</span>
            <h1 class="display-title" style="font-size:clamp(24px,4vw,38px)">{html.escape(str(study.get('title') or 'Custom Query'))}</h1>
            <div class="quote" style="max-width:740px;width:100%">
              <div style="font-size:11px;font-weight:700;text-transform:uppercase;color:#64748b;margin-bottom:4px">Query Logic</div>
              <div>{plain}</div>
              {url_block}
            </div>
            <div class="bars-box" style="max-width:740px">
              <div style="display:flex;justify-content:space-between;font-size:12px;color:#64748b">
                <strong style="text-transform:uppercase">Result Preview (Max 5)</strong>
                <span>Showing {len(preview)} of {int(totals.get('fetched_items') or 0):,} fetched · {int(totals.get('total_matching_reports') or 0):,} total in FAERS</span>
              </div>
              {table_block}
            </div>
            """
        )

    else:
        tto = payload.get("time_to_onset") or {}
        dd = payload.get("deduplication") or {}
        demo = payload.get("demographics") or {}
        sex_counts = demo.get("sex_distribution") or demo.get("sex_counts") or {}
        female_n = int(sex_counts.get("Female") or 0)
        male_n = int(sex_counts.get("Male") or 0)
        known_sex = female_n + male_n
        sex_split = (
            f"{round(female_n / known_sex * 100)}% F / {round(male_n / known_sex * 100)}% M"
            if known_sex > 0
            else "N/A"
        )
        med_age = demo.get("median_age_years")
        co_meds = (payload.get("top_co_medications") or [])[:5]
        screens.append(
            f"""
            <span class="pill pill-cyan">Structured Timing Snapshot</span>
            <div class="kicker">{drug} → {event_pt}</div>
            <div class="display-giant">{f"{tto.get('median_days')}d" if tto.get('median_days') is not None else 'N/A'}</div>
            <p class="lead">median reported days to onset across {int(tto.get('valid_n') or 0)} dated reports ({int(dd.get('unique_cases_analyzed') or 0)} unique reports analyzed).</p>
            <div class="meta-line">Snapshot {study_id} · Captured {created_at[:10]}</div>
            """
        )
        co_med_bars = ""
        if co_meds:
            max_cm = max([1] + [int(x.get("count") or 0) for x in co_meds])
            co_med_bars = '<div class="bars-box">' + "".join(
                f'<div class="bar-row"><div class="bar-head"><span>{html.escape(str(x.get("drug") or x.get("term") or ""))}</span>'
                f'<span>{int(x.get("count") or 0):,}</span></div>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{max(5, round(int(x.get("count") or 0) / max_cm * 100))}%"></div></div></div>'
                for x in co_meds
            ) + "</div>"
        screens.append(
            f"""
            <div class="kicker">Patient Profile &amp; Top Co-Medications</div>
            <div class="trio">
              <div class="trio-card"><div class="trio-num">{f"{med_age}y" if med_age is not None else "N/A"}</div><div class="trio-lbl">Median Age</div></div>
              <div class="trio-card"><div class="trio-num">{sex_split}</div><div class="trio-lbl">Sex Split</div></div>
              <div class="trio-card"><div class="trio-num">{int(dd.get('unique_cases_analyzed') or 0):,}</div><div class="trio-lbl">Unique Cases</div></div>
            </div>
            {co_med_bars}
            """
        )

    # Final Public Data Notice Screen
    screens.append(
        f"""
        <span class="pill pill-cyan">Important Public Data Notice</span>
        <h2 class="display-title" style="font-size:clamp(24px,3.8vw,38px)">How to Read This Snapshot</h2>
        <div class="quote">{html.escape(PUBLIC_DATA_NOTICE)}</div>
        """
    )
    return screens


def export_study_to_snapshot_html(study: dict[str, Any]) -> str:
    """Render a standalone, zero-dependency, airy light-mode Scroll Animation HTML file."""
    title = html.escape(str(study.get("title") or "PVS-Open Snapshot"))
    screens = _build_screens_html(study)
    sections_html = "\n".join(
        f'<section class="screen {"in-view" if i == 0 else ""}" id="s-{i}"><div class="inner">{body}</div>'
        + (f'<button class="cue" onclick="go({i+1})">Scroll ↓</button>' if i < len(screens) - 1 else "")
        + "</section>"
        for i, body in enumerate(screens)
    )
    dots_html = "".join(
        f'<button class="dot {"active" if i == 0 else ""}" id="d-{i}" onclick="go({i})" aria-label="Screen {i+1}"></button>'
        for i in range(len(screens))
    )
    embedded_meta = json.dumps(
        {"id": study.get("id"), "study_type": study.get("study_type"), "created_at": study.get("created_at")},
        ensure_ascii=False,
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{title} · PVS-Open Snapshot</title>
<style>
  :root {{ --bg:#fbfbfd; --glass:rgba(255,255,255,.78); --border:rgba(15,23,42,.08); --text:#0f172a; --dim:#475569; --indigo:#4f46e5; }}
  * {{ box-sizing:border-box; }}
  html,body {{ margin:0; height:100%; background:var(--bg); color:var(--text); font-family:Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; overflow:hidden; }}
  .bg {{ position:fixed; inset:0; z-index:0; pointer-events:none; background-image:radial-gradient(rgba(15,23,42,.05) 1px,transparent 1px); background-size:28px 28px; }}
  .orb {{ position:absolute; width:560px; height:560px; border-radius:50%; filter:blur(110px); opacity:.5; }}
  .o1 {{ top:-180px; left:-140px; background:radial-gradient(circle,#c7d2fe,transparent 70%); }}
  .o2 {{ bottom:-180px; right:-120px; background:radial-gradient(circle,#fecdd3,transparent 70%); }}
  .scroller {{ position:relative; z-index:2; height:100vh; overflow-y:auto; scroll-snap-type:y mandatory; scroll-behavior:smooth; }}
  .hud {{ position:fixed; top:16px; left:24px; z-index:10; background:var(--glass); border:1px solid var(--border); backdrop-filter:blur(16px); border-radius:999px; padding:7px 14px; font-size:12.5px; font-weight:700; }}
  .dots {{ position:fixed; right:22px; top:50%; transform:translateY(-50%); z-index:10; display:flex; flex-direction:column; gap:10px; }}
  .dot {{ width:9px; height:9px; border-radius:999px; border:none; background:rgba(15,23,42,.18); cursor:pointer; transition:all .3s; padding:0; }}
  .dot.active {{ height:26px; background:linear-gradient(180deg,#4f46e5,#ec4899); }}
  .screen {{ min-height:100vh; scroll-snap-align:start; display:flex; align-items:center; justify-content:center; padding:80px 24px 60px; position:relative; }}
  .inner {{ max-width:780px; width:100%; display:flex; flex-direction:column; align-items:center; text-align:center; gap:18px; opacity:0; transform:translateY(32px); filter:blur(6px); transition:all .75s cubic-bezier(.16,1,.3,1); }}
  .screen.in-view .inner {{ opacity:1; transform:translateY(0); filter:blur(0); }}
  .kicker {{ font-size:12px; font-weight:700; letter-spacing:.15em; text-transform:uppercase; color:var(--indigo); }}
  .display-title {{ margin:0; padding-bottom:.12em; font-size:clamp(32px,6vw,58px); font-weight:800; letter-spacing:-.04em; line-height:1.2; background:linear-gradient(125deg,#0f172a,#4f46e5); -webkit-background-clip:text; -webkit-text-fill-color:transparent; }}
  .display-giant {{ padding-bottom:.08em; font-size:clamp(54px,10vw,104px); font-weight:800; letter-spacing:-.05em; line-height:1.12; background:linear-gradient(135deg,#0f172a,#4f46e5,#db2777); -webkit-background-clip:text; -webkit-text-fill-color:transparent; }}
  .lead {{ margin:0; font-size:17px; color:var(--dim); max-width:560px; }}
  .caveat {{ margin:0; font-size:12.5px; color:#64748b; max-width:520px; }}
  .meta-line {{ font-size:12px; color:#94a3b8; }}
  .badges {{ display:flex; gap:8px; flex-wrap:wrap; justify-content:center; }}
  .pill {{ padding:5px 13px; border-radius:999px; font-size:11.5px; font-weight:700; letter-spacing:.04em; text-transform:uppercase; }}
  .pill-rose {{ background:#fff1f2; color:#e11d48; border:1px solid #fecdd3; }}
  .pill-amber {{ background:#fffbeb; color:#d97706; border:1px solid #fde68a; }}
  .pill-emerald {{ background:#ecfdf5; color:#059669; border:1px solid #a7f3d0; }}
  .pill-cyan {{ background:#eef2ff; color:#4f46e5; border:1px solid #c7d2fe; }}
  .trio {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; width:100%; max-width:680px; }}
  .trio-card {{ background:var(--glass); border:1px solid var(--border); border-radius:20px; padding:24px 16px; box-shadow:0 10px 30px -10px rgba(15,23,42,.08); }}
  .trio-num {{ font-size:34px; font-weight:800; }}
  .trio-lbl {{ font-size:11.5px; text-transform:uppercase; letter-spacing:.08em; color:var(--dim); margin-top:6px; }}
  .bars-box {{ width:100%; max-width:600px; background:var(--glass); border:1px solid var(--border); border-radius:22px; padding:24px; display:flex; flex-direction:column; gap:14px; text-align:left; }}
  .bar-head {{ display:flex; justify-content:space-between; font-size:14.5px; font-weight:600; margin-bottom:5px; }}
  .bar-track {{ height:10px; border-radius:999px; background:rgba(15,23,42,.07); overflow:hidden; }}
  .bar-fill {{ height:100%; border-radius:999px; background:linear-gradient(90deg,#0ea5e9,#4f46e5,#ec4899); }}
  .quote {{ max-width:620px; background:var(--glass); border:1px solid var(--border); border-left:4px solid var(--indigo); border-radius:16px; padding:20px 24px; text-align:left; font-size:14px; color:var(--dim); line-height:1.65; }}
  .cue {{ position:absolute; bottom:20px; left:50%; transform:translateX(-50%); background:none; border:none; color:#94a3b8; font-size:12px; letter-spacing:.1em; text-transform:uppercase; cursor:pointer; }}
</style>
</head>
<body>
  <div class="bg"><div class="orb o1"></div><div class="orb o2"></div></div>
  <div class="hud">PVS-Open · Offline Snapshot</div>
  <nav class="dots">{dots_html}</nav>
  <main class="scroller">{sections_html}</main>
  <script>
    window.__PVS_OPEN_SNAPSHOT__ = {embedded_meta};
    function go(i){{ document.getElementById('s-'+i)?.scrollIntoView({{behavior:'smooth'}}); }}
    const obs = new IntersectionObserver((entries)=>{{
      entries.forEach(e=>{{
        if(e.isIntersecting && e.intersectionRatio>=0.45){{
          e.target.classList.add('in-view');
          const idx = e.target.id.split('-')[1];
          document.querySelectorAll('.dot').forEach(d=>d.classList.remove('active'));
          document.getElementById('d-'+idx)?.classList.add('active');
        }}
      }});
    }}, {{threshold:[0.45]}});
    document.querySelectorAll('.screen').forEach(s=>obs.observe(s));
  </script>
</body>
</html>"""
