"""Build the offline dashboard and PowerPoint from the shared metric CSVs."""
import argparse
import json
from html import escape
from pathlib import Path

import pandas as pd


def load_metrics(path):
    return {p.stem: pd.read_csv(p) for p in path.glob("*.csv")
            if p.stem not in {"unified_feedback", "enriched_feedback", "analytical_data",
                              "cleaned_merge_feedback", "ai_classifications", "ai_review_sample",
                              "ai_merchant_recurrence", "ai_new_issue_candidates"}}


def dashboard(metrics, destination):
    sources = ("support", "survey", "review")
    month = metrics["monthly"].pivot(index="month", columns="source", values="events")
    coverage = metrics["ai_coverage"].set_index("source")
    data = {s: {"months": month[s].astype(int).tolist(), "total": int(coverage.at[s, "total"]),
                "eligible": int(coverage.at[s, "eligible"]), "labeled": int(coverage.at[s, "labeled"])}
            for s in sources}
    current = metrics["ai_coverage"].sum(numeric_only=True)
    coverage_status = (f"{int(current.labeled):,} labeled of {int(current.eligible):,} eligible events · "
                       f"{int(current.abstained):,} abstained · {int(current.failed):,} failed")
    historical = metrics.get("historical_ai_coverage")
    pilot_status = ""
    if historical is not None:
        pilot = historical.sum(numeric_only=True)
        pilot_status = (f"<p class='muted'><strong>Historical pilot</strong> {int(pilot.submitted)} inputs submitted, "
                        f"{int(pilot.labeled)} passed automated checks, and {int(pilot.reviewed)} accepted after review.</p>")
    table = lambda data: data.to_html(index=False, classes="metrics", border=0, escape=True)
    actions = metrics["ai_stakeholder_actions"]
    action_cards = []
    for row in actions.itertuples():
        excerpt = getattr(row, "evidence", "")
        quote = (f"<p><strong>Customer-reported experience</strong> ({escape(row.evidence_source)})</p>"
                 f"<blockquote>{escape(excerpt)}</blockquote>") if isinstance(excerpt, str) and excerpt else ""
        breakdown = json.loads(row.source_breakdown)
        channel_note = ", ".join(f"{entry['source']} {entry['adverse_events']}/{entry['labeled_events']}"
                                 for entry in breakdown)
        label = row.issue.replace("_", " ")
        action_cards.append(
            f"<h3>{escape(row.owner)} · {escape(label)}</h3>"
            f"<p><strong>Measured feedback</strong> {row.adverse_events:,}/{row.labeled_events:,} labeled events "
            f"reported an adverse impact, across {row.distinct_adverse_pairs:,} distinct source–comment inputs. "
            f"The contributing sources had {row.eligible_events:,} eligible events ({escape(channel_note)}).</p>"
            f"{quote}<p><strong>Interpretation to test</strong> {escape(row.hypothesis_to_test)}. "
            f"<strong>Proposed investigation</strong> {escape(row.proposed_action)}. "
            f"<strong>Independent evidence needed</strong> {escape(row.evidence_needed)}.</p>"
        )
    action_summary = "".join(action_cards) or "<p>Actions appear after recurring themes pass validation.</p>"
    if action_cards:
        method = "GenAI ranked the findings" if actions.selection_basis.eq("llm_ranked").all() else "Python screened the findings"
        action_summary = f"<p class='muted'>{method} using verified metrics and reported operational impact.</p>" + action_summary
    trends = metrics["ai_theme_trends"]
    changes = trends.loc[trends.source.eq("combined") & trends.signal.isin(["newly_observed", "increasing_share"])]
    trend_summary = ""
    if not changes.empty:
        changes = changes.sort_values(["month", "change_pp"], ascending=False).head(5)
        trend_summary = (
            "<h3>Changes in labeled feedback</h3>"
            + table(changes[["month", "label", "events", "labeled_events", "distinct_inputs",
                             "previous_labeled_events", "change_pp", "signal"]])
            + "<p class='muted'>Changes are descriptive screens based on the adjacent month and coverage. "
              "Each event is counted once per listed theme or tag.</p>"
        )
    comparisons = metrics["merchant_comparison"][["mode", "observed_groups", "multi_channel",
                                                   "three_channel", "multi_channel_pct"]].copy()
    comparisons["mode"] = comparisons["mode"].replace({
        "enabled": "Exact LS/POS cores", "disabled": "LS and POS separate",
        "five_digit": "Five-digit candidate keys", "official": "Official crosswalk",
    })
    comparisons.columns = ["Grouping rule", "Observed groups", "Multi-channel", "All 3", "Multi-channel %"]
    rates = metrics["review_by_month"][["month", "low_1_2", "valid_n", "low_pct"]].copy()
    rates.columns = ["Month", "1–2 stars", "Ratings", "1–2 stars (%)"]
    scores = metrics["score_summary"][["metric", "value", "valid_n"]].copy()
    scores.columns = ["Measure", "Value", "Responses"]
    categories = metrics["ticket_categories"].sort_values("events", ascending=False).head(5).copy()
    categories.columns = ["Category", "Tickets"]
    payload = json.dumps(data).replace("<", "\\u003c")
    destination.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lightspeed feedback intelligence</title>
<style>
:root{{--ink:#172c35;--muted:#46616a;--brand:#146d72;--line:#d7e3e2;--paper:#f0f6f5}}
*{{box-sizing:border-box}}
body{{margin:0;font:16px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--paper)}}
header{{background:#123a41;color:white;padding:2.4rem max(1.25rem,calc((100vw - 72rem)/2)) 2rem}}
header p{{color:#cce7e3;margin:.2rem 0}} h1{{margin:0;font-size:clamp(1.8rem,4vw,3rem);line-height:1.2}}
main{{max-width:74rem;margin:auto;padding:1.25rem}}
h2{{margin:0 0 .45rem;font-size:1.17rem}} p{{margin:.3rem 0 .7rem}}
.card{{background:white;border:1px solid var(--line);border-radius:14px;padding:1.1rem;min-width:0}}
.cols{{display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin-top:1rem}}
.control{{display:flex;justify-content:space-between;align-items:center;gap:1rem;flex-wrap:wrap}}
select{{font:inherit;padding:.35rem .6rem;border:1px solid #97b3b5;border-radius:7px;background:white;color:var(--ink)}}
.kpis{{display:flex;gap:2rem;flex-wrap:wrap;margin:.85rem 0}}
.kpis span{{display:block;color:var(--muted);font-size:.9rem}} .kpis strong{{font-size:1.6rem}}
.month{{display:grid;grid-template-columns:4.2rem 1fr 4rem;align-items:center;gap:.7rem;margin:.7rem 0}}
.track{{background:#eaf2f1;height:1rem;border-radius:4px;overflow:hidden}} .bar{{height:100%;background:var(--brand)}}
.month strong{{text-align:right;font-variant-numeric:tabular-nums}}
.metrics{{width:100%;border-collapse:collapse;font-size:.92rem}} .metrics th,.metrics td{{text-align:left;border-bottom:1px solid var(--line);padding:.4rem}}
.metrics th{{color:var(--muted);font-weight:650}} .muted{{color:var(--muted);font-size:.9rem}}
.scroll{{overflow-x:auto}} footer{{padding:.8rem 0;color:var(--muted);font-size:.88rem}}
@media(max-width:750px){{.cols{{grid-template-columns:1fr}}}}
</style></head>
<body><header><p>September–November 2026</p><h1>Lightspeed feedback intelligence</h1></header>
<main><section class="card"><div class="control"><h2>Feedback volume and AI coverage</h2>
<label>Channel <select id="source"><option value="all">All sources</option><option value="support">Support tickets</option>
<option value="survey">Surveys</option><option value="review">App Store reviews</option></select></label></div>
<div class="kpis" id="kpis" aria-live="polite"></div><div id="bars"></div>
<p class="muted">Events are individual submissions. The selected source shows eligible events and events with validated labels.</p>
</section>
<section class="card"><h2>Current AI coverage</h2><p>{coverage_status}</p>
<div class="scroll">{table(metrics["ai_coverage"][["source", "eligible", "unique_pairs", "labeled", "abstained", "failed", "reviewed"]])}</div>
<p class="muted">Reviewed counts distinct comments with a human review. Theme shares in the analytical tables use labeled events as their denominator.</p>{pilot_status}</section>
<section class="card"><h2>Evidence-backed stakeholder actions</h2>{action_summary}{trend_summary}
<p class="muted">ARR, realized losses, confirmed churn and regulatory findings require additional data.</p></section>
<div class="cols">
<section class="card"><h2>Low app ratings rose over the quarter</h2>{table(rates)}
<p class="muted">Compare iOS rollout exposure and telemetry before attributing the shift to a version.</p></section>
<section class="card"><h2>Channel scorecards</h2>{table(scores)}
<p class="muted">NPS is a point score. CSAT and app figures are percentages of valid scores at 4 or 5.</p></section>
<section class="card"><h2>Largest support categories</h2>{table(categories)}
<p class="muted">Category volume and ticket priority measure different things from merchant-reported severity.</p></section>
<section class="card"><h2>Merchant linkage sensitivity</h2><div class="scroll">{table(comparisons)}</div>
<p class="muted">Shares use observed groups in each scenario. The private review CSV uses five-digit candidate keys.</p></section>
</div><section class="card"><h2>eCommerce synchronization complaints by cohort</h2>
<div class="scroll">{table(metrics["ecommerce_sync_by_cohort"])}</div>
<p class="muted">Complaint shares use support tickets as the denominator. Affected merchants are distinct observed support merchant ID tokens.</p></section>
<footer>Source metrics use the three provided exports. Segment and score tables show the full assessment window.</footer></main>
<script>
const data = {payload};
const select = document.querySelector("#source");
const names = ["Sep", "Oct", "Nov"];
const max = Math.max(...names.map((_, i) => Object.values(data).reduce((sum, s) => sum + s.months[i], 0)));
function render() {{
  const rows = select.value === "all" ? Object.values(data) : [data[select.value]];
  const sum = field => rows.reduce((n, row) => n + row[field], 0);
  document.querySelector("#kpis").innerHTML = [["total","Feedback events"],["eligible","Eligible for AI"],["labeled","AI-labeled events"]]
    .map(([key,label]) => `<div><span>${{label}}</span><strong>${{sum(key).toLocaleString()}}</strong></div>`).join("");
  document.querySelector("#bars").innerHTML = names.map((month, i) => {{
    const count = rows.reduce((n,row) => n + row.months[i], 0);
    return `<div class="month"><span>${{month}}</span><div class="track" aria-hidden="true"><div class="bar" style="width:${{100*count/max}}%"></div></div><strong>${{count.toLocaleString()}}</strong></div>`;
  }}).join("");
}}
select.addEventListener("change",render);
render();
</script></body></html>""", encoding="utf-8")


def slides(metrics, destination):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.33), Inches(7.5)
    dark, teal, muted, background, pale, white = (
        "172C35", "146D72", "48626A", "EFF5F4", "D7E7E5", "FFFFFF")

    def color(code):
        return RGBColor.from_string(code)

    def rect(slide, x, y, w, h, fill):
        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb = color(fill)
        shape.line.fill.background()
        return shape

    def text(slide, x, y, w, h, value, font=18, ink=dark, bold=False):
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        frame = box.text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = Inches(0)
        frame.margin_top = Inches(0)
        for i, line in enumerate(str(value).split("\n")):
            p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            p.text = line
            p.font.name = "Aptos"
            p.font.size = Pt(font)
            p.font.bold = bold
            p.font.color.rgb = color(ink)
        return box

    def new(title, subtitle):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = color(background)
        rect(slide, 0, 0, 13.33, .14, teal)
        text(slide, .55, .38, 12.2, .65, title, 32, bold=True)
        text(slide, .57, 1.16, 12.05, .56, subtitle, 17, muted)
        rect(slide, .57, 7.03, 12.16, .015, "BCD2CF")
        text(slide, .57, 7.14, 11.9, .22, "Lightspeed feedback analysis   •   September–November 2026", 10, muted)
        return slide

    def card(slide, x, y, width, height, title, description, number=None):
        rect(slide, x, y, width, height, white)
        text(slide, x+.2, y+.15, width-.4, .39, title, 17, teal, True)
        if number is not None:
            text(slide, x+.2, y+.69, width-.4, .65, number, 31, dark, True)
        top = 1.46 if number is not None else .68
        text(slide, x+.2, y+top, width-.4, height-top-.1, description, 16)

    def bars(slide, x, y, w, title, labels, values, printed, maximum):
        text(slide, x, y, w, .42, title, 18, teal, True)
        for i, (label, value, annotation) in enumerate(zip(labels, values, printed)):
            row_y = y+.63+i*.56
            text(slide, x, row_y-.04, 2.05, .34, label, 15)
            rect(slide, x+2.07, row_y+.015, w-3.37, .22, pale)
            rect(slide, x+2.07, row_y+.015, max(.01, (w-3.37)*value/maximum), .22, teal)
            text(slide, x+w-1.21, row_y-.035, 1.33, .35, annotation, 14, dark, True)

    def narrative(slide, heading, body):
        rect(slide, .57, 5.77, 12.16, 1.04, "DCECEA")
        text(slide, .76, 5.9, 2.27, .65, heading, 16, teal, True)
        text(slide, 3.16, 5.88, 9.31, .83, body, 15)

    quality = metrics["quality"].set_index("source")
    rates = metrics["review_by_month"]
    first, last = rates.iloc[0], rates.iloc[-1]
    compare = metrics["merchant_comparison"].set_index("mode")
    off, on = compare.loc["disabled"], compare.loc["enabled"]
    tickets = metrics["ticket_categories"].set_index("ticket_category").events
    coverage = metrics["ai_coverage"].sum(numeric_only=True)
    scores = metrics["score_summary"].set_index("score_type")
    payment = metrics["text_mentions"].query("topic_mention == 'Payments' and source == 'support'").set_index("month")
    sep_payment = payment.loc["2026-09"]
    nov_payment = payment.loc["2026-11"]
    cohort = metrics["priority_cohort_source"].query("submission_source == 'in_app_chat'")

    def cohort_priority(name):
        subset = cohort[cohort.onboarding_cohort.eq(name)]
        high = subset.loc[subset.ticket_priority.isin(["high", "urgent"]), "events"].sum()
        return f"{high}/{subset.events.sum()}"

    total = int(quality.retained.sum())
    hardware = int(tickets["Hardware & Peripherals"])
    ticket_n = int(quality.at["support", "retained"])
    channel_delta = int(on.multi_channel - off.multi_channel)

    slide = new("Merchant feedback points to three priorities", f"{total:,} events across support, surveys and app reviews")
    card(slide, .57, 2.0, 3.91, 3.24, "App experience",
         "November reviews gave 1–2 stars more often than September reviews. Investigate iOS checkout and release exposure.",
         f"{first.low_pct:.1f}% → {last.low_pct:.1f}%")
    card(slide, 4.69, 2.0, 3.91, 3.24, "Hardware tickets",
         "Hardware was the largest ticket category. Track payment symptoms and audit intake rules before weighting priority.",
         f"{hardware:,}")
    card(slide, 8.8, 2.0, 3.93, 3.24, "Additional linked groups",
         "The provisional LS/POS rule changes cross-channel visibility. Validate the namespace before merchant outreach.",
         f"+{channel_delta}")
    narrative(slide, "Current AI coverage", f"{int(coverage.eligible):,} eligible events. {int(coverage.labeled):,} labeled, "
              f"{int(coverage.abstained):,} abstained, {int(coverage.failed):,} failed. "
              f"{int(coverage.reviewed):,} distinct inputs reviewed by a person.")

    slide = new("One event per submission", "Source readers → common schema → merchant grouping → validated shared metrics")
    for i, (source, label) in enumerate([("support", "Tickets"), ("survey", "Surveys"), ("review", "App reviews")]):
        row = quality.loc[source]
        card(slide, .57+i*4.11, 1.97, 3.92, 2.23, label,
             f"{int(row.blank_text)} blank comments · {int(row.missing_id)} missing merchant IDs", f"{int(row.retained):,}")
    text(slide, .59, 4.49, 11.9, .96,
         f"Exact LS/POS cores overlap on {int(metrics['merchant_candidates'].iloc[0,0])} candidate IDs. "
         f"Grouped events stay at {int(on.grouped_events):,}. "
         f"{int(on.ungrouped_events):,} missing or unresolved events remain in channel metrics.", 19)
    if "missed_duplicates" in quality:
        narrative(slide, "Ticket audit",
                  f"{int(quality.at['support', 'marked_merged'])} source-flagged and "
                  f"{int(quality.at['support', 'missed_duplicates'])} newly identified duplicate tickets. "
                  "Review the paired submissions before interpreting ticket volume as distinct incidents.")

    slide = new("Low app ratings rose through November", "Review ratings and survey scores give distinct views of channel feedback.")
    bars(slide, .65, 2, 6.18, "Reviews giving 1–2 stars", ["September", "October", "November"],
         rates.low_pct.tolist(), [f"{v:.1f}%" for v in rates.low_pct], 50)
    text(slide, .68, 4.46, 5.9, .67,
         "Counts by month  " + " · ".join(f"{int(r.low_1_2)}/{int(r.valid_n)}" for _, r in rates.iterrows()), 15, muted)
    card(slide, 7.1, 2.0, 5.62, 1.47, "Survey NPS",
         f"{scores.at['nps','value']:+.2f} on {int(scores.at['nps','valid_n']):,} NPS responses")
    card(slide, 7.1, 3.63, 5.62, 1.47, "Survey CSAT",
         f"{scores.at['csat','value']:.1f}% scored 4 or 5 · {int(scores.at['csat','valid_n']):,} responses")
    narrative(slide, "iOS release review", "November iOS reviews were all version 6.4.2. Use active-device exposure, checkout completion and crash logs to test a release effect.")

    slide = new("Support volume and priority point to different work", "Ticket priority describes routing. AI enrichment classifies reported impact.")
    mix = metrics["ticket_category_priority"].copy()
    mix["elevated"] = mix.ticket_priority.isin(["high", "urgent"])
    groups = ["Hardware & Peripherals", "Payments & Settlements", "eCommerce & Omnichannel"]
    totals = [int(tickets[k]) for k in groups]
    elevated = [int(mix.loc[mix.ticket_category.eq(k) & mix.elevated, "events"].sum()) for k in groups]
    labels = ["Hardware", "Payments", "eCommerce"]
    bars(slide, .65, 2.12, 5.9, "Ticket volume", labels, totals, [str(t) for t in totals], max(totals))
    bars(slide, 6.78, 2.12, 5.9, "High or urgent priority", labels, [a/b for a,b in zip(elevated,totals)],
         [f"{a}/{b}" for a,b in zip(elevated,totals)], 1)
    text(slide, .68, 4.53, 11.92, .79,
         f"Hardware represents {100*hardware/ticket_n:.1f}% of tickets. Payment text mentions rose from "
         f"{sep_payment.mentions}/{sep_payment.text_n} in September to "
         f"{nov_payment.mentions}/{nov_payment.text_n} in November.", 18)
    narrative(slide, "Verify impact", "Track authorization declines, payout delays and recovery duration. Audit intake policy before using coded priority to allocate incident response.")

    slide = new("Merchant linkage and priority need validation", "Account overlap is provisional. Cohort comparisons use feedback events.")
    grouping_cards = [("LS and POS separate", off), ("Exact LS/POS cores", on)]
    if "five_digit" in compare.index:
        grouping_cards.append(("Five-digit candidate keys", compare.loc["five_digit"]))
    width = (12.16 - .2 * (len(grouping_cards) - 1)) / len(grouping_cards)
    for i, (label, row) in enumerate(grouping_cards):
        card(slide, .57 + i * (width + .2), 1.93, width, 2.46, label,
             f"{int(row.multi_channel):,} groups in multiple channels ({row.multi_channel_pct:.1f}%).",
             f"{int(row.observed_groups):,} groups")
    text(slide, .67, 4.62, 11.99, .8,
         f"Within in-app chat, {cohort_priority('legacy_mig_2026_09B')} September migration tickets were high "
         f"or urgent versus {cohort_priority('legacy_mig_2026_06A')} June migration tickets.", 19)
    narrative(slide, "Check the cohort", "Compare issue mix and migration completion. Confirm how cohort tags and ticket priorities were assigned before interpreting the gap.")

    slide = new("Validate the signals before acting at scale", "Track outcomes that establish the merchant impact behind each feedback pattern.")
    actions = [
        ("Product Engineering", "Compare iOS rollout cohorts with device exposure, checkout completion, latency and crash logs."),
        ("Payments Operations", "Join payment and settlement cases to transaction failures, delays and time to recovery."),
        ("Support Operations", "Audit intake priority and migration tags. Test printer and hardware self-service against repeat contacts."),
        ("Merchant Data and AI Governance", "Confirm official merchant IDs and refine impact rules and validation diagnostics."),
    ]
    for i, (owner, outcome) in enumerate(actions):
        y = 1.86+i*1.0
        rect(slide, .57, y, 12.16, .86, white)
        text(slide, .76, y+.14, 3.17, .59, owner, 17, teal, True)
        text(slide, 3.95, y+.14, 8.5, .63, outcome, 17)
    slide = new("What the historical AI pilot surfaced", "GPT-5.4 mini · Eight comments per source · Exploratory examples")
    examples = [
        ("Hardware", "Reader pairing disrupted checkout. Compare pairing failures and recovery events."),
        ("Inventory", "Variant synchronization lag slowed operations. Measure warehouse-to-POS latency."),
        ("Checkout", "One survey reported smooth checkout during a rush. Compare peak-period responsiveness."),
    ]
    for i, (heading, detail) in enumerate(examples):
        card(slide, .57+i*4.11, 1.85, 3.92, 2.42, heading, detail)
    narrative(slide, "Review findings", "Eight rows inspected across seven distinct texts. Three accepted. Refine workflow scope, filter auto-replies and record specific validation errors.")
    sync = metrics["ecommerce_sync_by_cohort"].set_index("onboarding_cohort")
    sep = sync.loc["legacy_mig_2026_09B"]
    june = sync.loc["legacy_mig_2026_06A"]
    slide = new("Sync complaints cluster in September batch 09B",
                "eCommerce & Omnichannel support tickets with synchronization complaints")
    card(slide, .57, 1.85, 3.92, 2.8, "September batch 09B",
         f"{int(sep.sync_complaint_tickets)} of {int(sep.support_tickets)} support tickets had sync complaints.",
         f"{sep.sync_share_of_cohort_support_pct:.2f}%")
    card(slide, 4.68, 1.85, 3.92, 2.8, "June batch 06A",
         f"{int(june.sync_complaint_tickets)} of {int(june.support_tickets)} support tickets had sync complaints.",
         f"{june.sync_share_of_cohort_support_pct:.2f}%")
    card(slide, 8.79, 1.85, 3.92, 2.8, "Observed merchants in 09B",
         "Distinct support merchant ID tokens among matching complaints.",
         str(int(sep.observed_affected_merchants)))
    narrative(slide, "Next check", "Compare migration logs and exposure by batch. Validate the three recurring descriptions against incident records.")
    actions = metrics["ai_stakeholder_actions"]
    slide = new("Evidence-backed stakeholder actions",
                "Reported impact and recurring issues guide the proposed checks")
    for i, row in enumerate(actions.head(3).itertuples()):
        label = row.issue.replace("_", " ")
        card(slide, .57+i*4.11, 1.85, 3.92, 3.5, f"{row.owner} · {label}",
             f"{row.adverse_events}/{row.labeled_events} labeled events across contributing sources reported this impact. "
             f"Test {row.hypothesis_to_test.lower()}. Check {row.evidence_needed.lower()}.")
    if actions.empty:
        text(slide, .75, 2.1, 11.5, 1, "Actions will appear after recurring themes pass validation.", 23)
    narrative(slide, "Scope", "ARR, realized losses, confirmed churn and regulatory findings require additional datasets.")
    deck.save(destination)


def full_eda_report(eda, destination):
    """Render verified deterministic tables with embedded figures."""
    from base64 import b64encode
    from html import escape
    from io import BytesIO

    from matplotlib.figure import Figure
    from pandas.plotting import scatter_matrix

    tables = eda["tables"]
    sections = {
        "overview": ("Dataset overview", "Raw inputs, the cleaned event inventory, and the analytical text subset use different denominators."),
        "profiling": ("Dataset profiling", "Profiles use the actual source inventories. Identifier patterns, timestamp formats, and text length bands summarize private fields."),
        "quality": ("Data quality and completeness", "Missing counts apply to expected source fields. Exact duplicate removal and later-ticket flags are separate measures."),
        "volume": ("Feedback volume and source distributions", "Counts use cleaned events in the analysis window. The locale view uses app reviews. Unknown platform or version values remain visible."),
        "tickets": ("Ticket distributions", "Each percentage uses all dated support tickets. These are intake counts."),
        "scores": ("Score distributions and standardization", "CSAT and stars rescale from 1–5. NPS responses rescale from 0–10. The native KPI table retains each instrument’s definition."),
        "satisfaction": ("Satisfaction analysis", "The standardized tables use the 0–100 score, with low scores at 25 or below and high scores at 75 or above. The instrument breakdowns show pooled 0–100 results alongside separate native-scale results. Each valid score contributes once to the pooled result, including responses with blank comments. NPS response scores use the individual 0–10 survey responses."),
        "merchants": ("Merchant analysis", "The merchant grouping rule defines which ID formats are treated as belonging to the same group. The ranking and group detail display the proposed LS-xxxxx IDs under the five-digit candidate rule. These groupings are provisional."),
        "trends": ("Temporal and trend analysis", "Events use source calendar dates. Weeks begin on Monday, and the rate uses the number of days inside the analysis window. The first and last weeks are partial."),
        "statistics": ("Statistical analysis and relationships", "Exploratory rank-based tests use one summary per observed identifier within a source. CSAT group tests use medians from tokens seen in a single group. P-values use a Bonferroni adjustment across the tests shown. Repeated templates, channel selection and candidate identity limit inference."),
        "anomalies": ("Anomaly and outlier analysis", "The 1.5 × IQR rule identifies unusually high or low daily volumes and unusual native scores. Flags are screening signals. Partial weeks and weekday effects can influence patterns."),
        "methods": ("Methodology and limitations", "The original three exports anchor the raw views. The cleaned inventory retains source events and flags repeated tickets. Text analysis uses its filtered population. Timestamps with explicit offsets convert to UTC, and unzoned clock times are interpreted as UTC. Language labels are keyword-based hints. Merchant-level interpretation depends on the grouping scenario and source coverage. Reported patterns describe observed feedback and require corroboration for causal conclusions."),
    }
    overview = tables["overview"]["Population reconciliation"]
    reconciliation = tables["quality"]["Raw and cleaned reconciliation"]
    scores = tables["satisfaction"]["Overall standardized satisfaction"].iloc[0]
    tickets = tables["tickets"]["ticket_category"].iloc[0]
    daily_flags = tables["anomalies"]["Days outside daily fences"].flag.value_counts()
    merchant_scenarios = tables["merchants"]["Matching sensitivity"].set_index("mode")
    groups = tables["merchants"]["Candidate group detail"]
    grouping_labels = {
        "enabled": "Match LS and POS IDs on exact numeric core",
        "disabled": "Keep LS and POS IDs separate",
        "five_digit": "Match recognized IDs on five-digit core",
        "official": "Match using official ID crosswalk",
    }
    observations = {
        "overview": f"{overview.raw.sum():,} raw events, {overview.cleaned.sum():,} cleaned events, and "
                    f"{overview.analytical.sum():,} retained for text analysis.",
        "quality": f"The raw exports contain {reconciliation.missing_id_raw.sum():,} missing merchant IDs. "
                   f"The cleaned inventory contains {reconciliation.missing_id_cleaned.sum():,}.",
        "tickets": f"{tickets.value} was the largest ticket category "
                   f"({tickets.events:,}/{tickets.denominator:,}, {tickets.pct:.2f}%).",
        "satisfaction": f"The pooled median was {scores['median']:.0f}/100. "
                        f"{int(scores.low_n):,}/{int(scores.n):,} responses scored 25 or lower ({scores.low_pct:.2f}%).",
        "merchants": f"The five-digit candidate rule produced {merchant_scenarios.at['five_digit','observed_groups']:,} "
                     f"observed groups. Exact LS/POS core matching produced "
                     f"{merchant_scenarios.at['enabled','observed_groups']:,}.",
        "anomalies": f"The daily screen found {daily_flags.get('Unusually high', 0)} unusually high "
                     f"source-days and {daily_flags.get('Unusually low', 0)} unusually low source-days.",
    }
    screen = tables["quality"]["Analytical screening"]
    source_names = {"support": "Support tickets", "survey": "Surveys", "review": "App reviews"}
    exclusions = {"automated_ticket": "automated or closure-only", "duplicate_record": "duplicates",
                  "no_useful_text": "blank or low-information comments"}
    screen_rows = []
    for source, rows in screen.groupby("source", sort=False):
        excluded = rows.ai_exclusion_reason.notna() & rows.ai_exclusion_reason.ne("").fillna(False)
        reasons = [
            f"{row.events:,} {exclusions.get(row.ai_exclusion_reason, row.ai_exclusion_reason)}"
            for row in rows.loc[excluded].itertuples()
        ]
        screen_rows.append({"Source": source_names.get(source, source),
                            "Included": int(rows.loc[~excluded, "events"].sum()),
                            "Excluded": int(rows.loc[excluded, "events"].sum()),
                            "Reason for exclusion": ", ".join(reasons) or "None"})
    screening = pd.DataFrame(screen_rows)
    tables = {**tables, "quality": {"Analytical screening": screening, **{
        key: value for key, value in tables["quality"].items() if key != "Analytical screening"
    }}}

    descriptions = {
        "Population reconciliation": "Counts events from raw intake through the cleaned inventory to the screened text dataset, by source.",
        "Raw field profile": "Profiles every input field by source. Missing and completeness percentages use all rows in that source; validation checks apply to populated values.",
        "Raw value distributions": "Shows frequencies among populated source values. Patterns replace private identifiers and exact timestamps, and length bands summarize free text.",
        "Cleaned field profile": "Profiles fields after deterministic cleaning and normalization. Missing percentages use the cleaned source population for each field.",
        "Cleaned value distributions": "Shows normalized field values and safe patterns by source. Each share uses the populated values for that field.",
        "Raw and cleaned reconciliation": "Traces source event counts, exact duplicates, missing merchant IDs, and validation flags through cleaning. Later duplicate-ticket candidates are flagged in the event inventory.",
        "Source quality checks": "Counts quality issues by source. Source-marked and newly identified duplicates are tracked separately, and automated closure and explicit reply indicators can overlap.",
        "Merchant formats": "Breaks cleaned events down by original merchant ID format and status under the active linkage rule. Counts measure feedback events.",
        "Language and locale": "Counts cleaned events by text-language hint and app-review locale. Keyword-based language hints and store locale describe different attributes.",
        "Analytical screening": "Reconciles all cleaned events into included and excluded rows. Each excluded row is counted once, with duplicates evaluated first.",
        "Native KPIs": "Reports NPS and the 4–5 response shares for CSAT and app ratings. Each KPI uses the valid responses for its own instrument.",
        "Score distribution on both scales": "Counts responses at each native score and its standardized equivalent. Percentages use valid responses within each instrument.",
        "Pooled 0–100 frequency": "Counts the pooled standardized scores across valid NPS, CSAT, and app-rating responses. Each response contributes once to the denominator.",
        "Overall standardized satisfaction": "Summarizes all valid scores after rescaling to 0–100. Low and high percentages each use the displayed response count.",
        "Matching sensitivity": "Compares how ID linkage rules change grouping of cleaned feedback. Multi-channel share is the percentage of observed groups with events from at least two sources under that rule.",
        "Top 10 groups by rank": f"Ranks five-digit candidates by cleaned feedback volume and shows the contributing sources. Each share uses the {groups.events.sum():,} events assigned to candidate groups.",
        "Observed groups by event count": f"Each row shows how many of the {len(groups):,} candidates have exactly the stated number of cleaned events, plus the total events and their sources for those groups. See Candidate group detail for the IDs in each volume band.",
        "Candidate group detail": "Lists the proposed standardized merchant ID and source counts for every observed five-digit candidate group. Use Feedback events to find the groups in a particular feedback-volume band.",
        "Migration cohort sync complaints": "Counts explicit eCommerce synchronization complaints within onboarding cohorts. The cohort complaint rate uses all support tickets from that cohort; the concentration share uses all matching complaints.",
        "Weekly feedback": "Counts cleaned events by source and Monday-start week. Events per day divides volume by the number of days inside the study window.",
        "Monthly feedback": "Counts cleaned feedback events by source and source-calendar month. Rows represent intake volume for the observed window.",
        "Daily feedback": "Tracks cleaned events by source calendar day, including zero-volume days, and shows source-specific outlier fences.",
        "Exploratory tests": "Reports rank-based tests on observed identifier summaries, with the sample size, method, and adjusted p-value. An adjusted p-value below 0.05 is treated as exploratory evidence under the stated assumptions.",
        "Support Spearman matrix": "Shows rank correlations among register count, ticket volume, and high-priority share for observed support identifiers. Coefficients range from −1 to +1.",
        "Pair-plot data summary": "Summarizes numeric support variables behind the pair plots. Each observation represents an observed support identifier with the required fields.",
        "Daily volume fences": "Shows source-specific daily quartiles and the lower and upper 1.5 × IQR screening thresholds. The complete analysis-window calendar defines the population.",
        "Days outside daily fences": "Lists source-days outside their volume thresholds. Flags are descriptive candidates for investigation.",
        "Peak day context": "Lists each source’s highest-volume day and the observed merchant-group concentration on that day. The median daily volume includes zero-count days.",
        "Score fences by native scale": "Uses each instrument’s native score distribution to calculate 1.5 × IQR fences. The outlier rate uses valid responses within that instrument.",
    }
    labels = {
        "source": "Feedback events by source", "platform": "Feedback events by platform", "app_version": "Feedback events by app version",
        "text_language_hint": "Feedback events by language hint", "reviewer_locale": "App reviews by reviewer locale",
        "ticket_category": "Support tickets by category", "ticket_priority": "Support tickets by priority",
        "plan_tier": "Support tickets by plan tier", "submission_source": "Support tickets by intake channel",
        "onboarding_cohort": "Support tickets by onboarding cohort", "register_count": "Support tickets by register count",
        "Matching sensitivity": "Merchant grouping rules and coverage",
        "Top 10 groups by rank": "Top 10 candidate merchant groups by feedback volume",
        "Observed groups by event count": "Candidate groups by number of feedback events",
    }
    for label in tables["volume"]:
        population = "all dated app reviews" if label == "reviewer_locale" else "all dated cleaned feedback events"
        descriptions[label] = f"Shows counts and shares of {population}. Missing or unavailable values have their own row."
    for label in tables["tickets"]:
        descriptions[label] = "Shows cleaned support tickets in the analysis window. Each percentage uses all dated support tickets."
    instrument_breakdown_prefix = "Native and standardized scores by "
    for label in tables["satisfaction"]:
        if label.startswith("By "):
            population = ("scored survey responses" if label in {"By product area", "By respondent role"}
                          else "scored app reviews" if label in {"By reviewer locale", "By app platform"}
                          else "all scored feedback responses")
            descriptions[label] = (f"Summarizes valid standardized scores for {population} {label.lower()}. "
                                   "Each low and high percentage uses the response count in that row.")
        if label.startswith(instrument_breakdown_prefix):
            dimension = label.removeprefix(instrument_breakdown_prefix)
            population = (
                "survey responses" if dimension in {"product area", "respondent role"}
                else "app reviews" if dimension in {"reviewer locale", "app platform"}
                else "surveys and app reviews"
            )
            descriptions[label] = (
                f"Shows means and medians by {dimension} for valid scores from {population}. "
                "Each native row uses the listed instrument and response count, and the pooled row "
                "combines those same responses on the 0–100 scale."
            )
    screening_totals = screening[["Included", "Excluded"]].sum()
    observations["screening"] = (
        f"{screening_totals.Included:,} events passed screening and {screening_totals.Excluded:,} were excluded. "
        "All app reviews passed."
        if screening.loc[screening.Source.eq("App reviews"), "Excluded"].sum() == 0
        else f"{screening_totals.Included:,} events passed screening and {screening_totals.Excluded:,} were excluded."
    )
    table_observations = {
        "Population reconciliation": observations["overview"],
        "Analytical screening": observations["screening"],
        "Raw and cleaned reconciliation": observations["quality"],
        "ticket_category": observations["tickets"],
        "Overall standardized satisfaction": observations["satisfaction"],
        "Matching sensitivity": observations["merchants"],
        "Days outside daily fences": observations["anomalies"],
    }
    source_counts = tables["volume"]["source"].iloc[0]
    table_observations["source"] = (
        f"{source_names.get(source_counts.value, source_counts.value)} contributed the most events "
        f"({source_counts.events:,}/{source_counts.denominator:,}, {source_counts.pct:.2f}%)."
    )
    native = tables["scores"]["Native KPIs"]
    table_observations["Native KPIs"] = (
        f"NPS was {native.loc[native.score_type.eq('nps'), 'value'].iat[0]:+.2f}. "
        f"The 4–5 response shares were {native.loc[native.score_type.eq('csat'), 'value'].iat[0]:.2f}% "
        f"for CSAT and {native.loc[native.score_type.eq('rating'), 'value'].iat[0]:.2f}% for app ratings."
    )
    for label in ("By respondent role", "By product area"):
        named_segments = tables["satisfaction"][label].query("segment != '(unknown)'")
        if not named_segments.empty:
            highest = named_segments.loc[named_segments["mean"].idxmax()]
            lowest = named_segments.loc[named_segments["mean"].idxmin()]
            high_label = highest.segment.replace("_", " ")
            low_label = lowest.segment.replace("_", " ").capitalize()
            table_observations[label] = (
                f"{low_label} had the lowest observed mean ({lowest['mean']:.2f}/100, "
                f"{int(lowest.n):,} responses), and {high_label} the highest ({highest['mean']:.2f}/100, "
                f"{int(highest.n):,} responses). This is a descriptive comparison."
            )
    if not groups.empty:
        leading_group = groups.iloc[0]
        table_observations["Top 10 groups by rank"] = (
            f"{leading_group.proposed_standardized_merchant_id} appears first with {leading_group.events:,} events "
            f"({leading_group.support:,} support tickets, {leading_group.survey:,} surveys "
            f"and {leading_group.review:,} app reviews)."
        )
        table_observations["Observed groups by event count"] = (
            f"{len(groups):,} candidate groups account for {groups.events.sum():,} cleaned events."
        )
    cohort_data = tables["merchants"]["Migration cohort sync complaints"]
    largest_cohort = cohort_data.loc[cohort_data.sync_complaint_tickets.idxmax()]
    table_observations["Migration cohort sync complaints"] = (
        f"{largest_cohort.onboarding_cohort} accounted for {int(largest_cohort.sync_complaint_tickets):,} "
        f"of {int(cohort_data.sync_complaint_tickets.sum()):,} matching complaints."
    )
    support_weeks = tables["trends"]["Weekly feedback"].query("source == 'support'")
    peak = support_weeks.loc[support_weeks.events.idxmax()]
    table_observations["Weekly feedback"] = (
        f"Support ticket volume peaked at {int(peak.events):,} events in the week of {peak.week_start} "
        f"({int(peak.days_in_window)} in-window days)."
    )
    tests = tables["statistics"]["Exploratory tests"]
    significant = tests.loc[tests.adjusted_p.lt(.05)]
    if len(significant):
        first = significant.iloc[0]
        table_observations["Exploratory tests"] = (
            f"{first.comparison.replace('_', ' ')} meets the exploratory threshold "
            f"(adjusted p = {first.adjusted_p:.3g}; n = {int(first.n):,}). "
            f"{len(significant)} of {int(tests.adjusted_p.notna().sum())} performed tests meet the threshold."
        )
    elif tests.adjusted_p.notna().any():
        table_observations["Exploratory tests"] = "All performed tests have adjusted p-values of 0.05 or higher."
    charts = {}

    def embed(section, fig, title, table_name, description, interpretation):
        output = BytesIO()
        fig.savefig(output, format="png", dpi=145, bbox_inches="tight", facecolor="white")
        encoded = b64encode(output.getvalue()).decode("ascii")
        charts.setdefault(section, []).append(
            f'<figure><img alt="{escape(title)}" src="data:image/png;base64,{encoded}">'
            f'<figcaption><strong>{escape(title)}</strong>'
            f'<p><b>Description</b> {escape(description)} '
            f'See {escape(labels.get(table_name, table_name))}.</p>'
            f'<p><b>Interpretation</b> {escape(interpretation)}</p></figcaption></figure>'
        )

    def axes(title, xlabel, ylabel, size=(8, 3.5)):
        fig = Figure(figsize=size, layout="constrained")
        ax = fig.subplots()
        ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
        ax.grid(axis="y", alpha=.25)
        return fig, ax

    screen_plot = screening.sort_values("Source")
    fig, ax = axes("Analytical screening by source", "Cleaned events", "", size=(6.3, 2.4))
    ax.barh(screen_plot.Source, screen_plot.Included, color="#146d72", label="Included")
    ax.barh(screen_plot.Source, screen_plot.Excluded, left=screen_plot.Included,
            color="#ac6a38", label="Excluded")
    ax.legend(loc="lower right")
    embed("quality", fig, "Analytical screening by source", "Analytical screening",
          "Bars divide each source’s cleaned events into included and excluded records.", observations["screening"])

    for section, table_name, title in [
        ("volume", "platform", "Feedback volume by platform"),
        ("tickets", "ticket_category", "Support ticket intake by category"),
    ]:
        data = tables[section][table_name].sort_values("events", ascending=True)
        fig, ax = axes(title, "Feedback events", "", size=(6.3, 3.5))
        ax.barh(data.value, data.events, color="#146d72")
        leading = data.loc[~data.value.str.startswith("(")].iloc[-1]
        embed(section, fig, title, table_name, descriptions[table_name],
              f"{leading.value} had the most reported events ({leading.events:,}, {leading.pct:.2f}% of this population).")

    pool = tables["scores"]["Pooled 0–100 frequency"]
    fig, ax = axes("Distribution of standardized satisfaction", "Score on 0–100 scale", "Responses")
    ax.hist(pool.value, weights=pool.events, bins=range(-2, 104, 5), color="#146d72", edgecolor="white")
    peak_score = pool.loc[pool.events.idxmax()]
    embed("scores", fig, "Standardized satisfaction histogram", "Pooled 0–100 frequency",
          "The histogram pools valid scores from the three instruments after rescaling.",
          f"{peak_score.value:g}/100 was the most common score ({int(peak_score.events):,} responses).")
    scale = tables["scores"]["Score distribution on both scales"]
    boxes = [block.standardized_score_0_100.repeat(block.events).tolist() for _, block in scale.groupby("score_type")]
    fig, ax = axes("Standardized satisfaction across instruments", "Instrument", "Score on 0–100 scale")
    ax.boxplot(boxes, tick_labels=sorted(scale.score_type.unique()))
    ax.set_ylim(-3, 103)
    from statistics import median

    instrument_medians = [f"{kind.upper()} {median(scores):g}/100"
                          for kind, scores in zip(sorted(scale.score_type.unique()), boxes)]
    embed("satisfaction", fig, "Standardized score box plots by instrument", "By instrument",
          "The boxes compare medians and middle halves of the valid rescaled responses within each instrument.",
          "Median scores were " + ", ".join(instrument_medians) + ".")

    weeks = tables["trends"]["Weekly feedback"]
    fig, ax = axes("Weekly feedback intensity", "Week of", "Events per in-window day", size=(9, 3.6))
    for source, block in weeks.groupby("source"):
        ax.plot(pd.to_datetime(block.week_start), block.events_per_day, marker="o", label=source)
    ax.legend()
    fig.autofmt_xdate()
    peak_week = weeks.loc[weeks.events_per_day.idxmax()]
    embed("trends", fig, "Weekly feedback by source", "Weekly feedback",
          "Points show events per in-window day for each source and Monday-start week.",
          f"The highest daily rate was {peak_week.events_per_day:.2f} for {peak_week.source} "
          f"in the week starting {peak_week.week_start}.")

    frequency = tables["merchants"]["Observed groups by event count"]
    fig, ax = axes("Distribution of feedback across candidate groups", "Feedback events per group", "Observed groups")
    ax.bar(frequency.events_per_group, frequency.observed_groups, color="#336b87")
    single = frequency.loc[frequency.events_per_group.eq(1), "observed_groups"].sum()
    embed("merchants", fig, "Candidate groups by number of feedback events",
          labels["Observed groups by event count"],
          "Each bar counts observed five-digit candidate groups with that volume of cleaned feedback.",
          f"{single:,} of {int(frequency.observed_groups.sum()):,} candidate groups appear in exactly one event.")

    daily = tables["trends"]["Daily feedback"]
    daily_support = daily[daily.source.eq("support")]
    fig, ax = axes("Support intake and daily screening fences", "Date", "Support tickets", size=(7, 3.2))
    dates = pd.to_datetime(daily_support.date)
    ax.plot(dates, daily_support.events, color="#146d72", label="Tickets")
    for field in ("lower", "upper"):
        ax.plot(dates, daily_support[field], linestyle="--", color="#ac6a38",
                label="IQR fences" if field == "upper" else None)
    ax.legend()
    fig.autofmt_xdate()
    support_peak = daily_support.loc[daily_support.events.idxmax()]
    embed("anomalies", fig, "Support intake and daily screening fences", "Daily feedback (Trends section)",
          "The line uses all support source-days. Dashed lines show the support-specific lower and upper fences.",
          f"Support intake peaked at {int(support_peak.events)} tickets on {support_peak.date}, "
          f"against an upper screening fence of {support_peak.upper:g}.")

    fields = {"median_registers": "Median registers", "ticket_events": "Tickets", "high_priority_pct": "High or urgent %"}
    matrix = tables["statistics"]["Support Spearman matrix"].set_index("variable")
    fig, ax = axes("Exploratory rank associations in support", "Merchant summary variable", "Merchant summary variable",
                   size=(7, 4.3))
    plot = ax.imshow(matrix.to_numpy(), vmin=-1, vmax=1, cmap="RdBu_r")
    ax.grid(False)
    ax.set_xticks(range(len(matrix.columns)), [fields[column] for column in matrix.columns], rotation=15)
    ax.set_yticks(range(len(matrix.index)), [fields[column] for column in matrix.index])
    for i, row in enumerate(matrix.to_numpy()):
        for j, number in enumerate(row):
            if pd.notna(number):
                ax.text(j, i, f"{number:.2f}", ha="center", va="center",
                        color="white" if abs(number) > .65 else "#192f3b")
    fig.colorbar(plot, ax=ax, label="Spearman coefficient")
    coefficient = matrix.at["median_registers", "ticket_events"]
    embed("statistics", fig, "Support rank-correlation heatmap", "Support Spearman matrix",
          "Cells show Spearman rank correlations for summaries at the observed support identifier level.",
          f"Median registers and ticket volume had a descriptive rank correlation of {coefficient:.3f}.")
    pairs = eda["pair_data"].rename(columns=fields)
    if len(pairs) >= 10 and pairs.nunique().gt(1).all():
        fig = Figure(figsize=(8, 8), layout="constrained")
        grid = fig.subplots(len(pairs.columns), len(pairs.columns))
        scatter_matrix(pairs, ax=grid, diagonal="hist", alpha=.27, color="#146d72", s=12)
        fig.suptitle("Relationships among observed support ID summaries")
        one_ticket = pairs.Tickets.eq(1).sum()
        embed("statistics", fig, "Pair plots for register count, ticket count and priority share", "Pair-plot data summary",
              "Each point is one observed support identifier with all three measures available.",
              f"{one_ticket:,} of {len(pairs):,} plotted identifiers had one ticket, so their priority shares "
              "can only be 0% or 100%.")

    links = "".join(f'<a href="#{key}">{escape(title)}</a>' for key, (title, _) in sections.items())
    satisfaction_headers = {
        "n": "Responses", "mean": "Mean (0–100)", "median": "Median (0–100)",
        "low_pct": "% low (≤25)", "high_pct": "% high (≥75)", "low_n": "Low responses",
        "high_n": "High responses", "nps_responses": "NPS responses", "csat_responses": "CSAT responses",
        "app_ratings": "App ratings", "sd": "Std. dev.", "q1": "25th percentile", "q3": "75th percentile",
    }
    instrument_labels = {
        "standardized": "Pooled standardized score", "nps": "NPS response score",
        "csat": "CSAT", "rating": "App rating",
    }
    score_scales = {"standardized": "0–100", "nps": "0–10", "csat": "1–5", "rating": "1–5"}
    merchant_headers = {
        "mode": "Merchant grouping rule", "events": "Feedback events", "grouped_events": "Events with a group",
        "ungrouped_events": "Events without a group", "observed_groups": "Observed groups",
        "multi_channel": "Groups in 2+ sources", "three_channel": "Groups in all 3 sources",
        "multi_channel_pct": "% of groups in 2+ sources",
        "proposed_standardized_merchant_id": "Proposed standardized merchant ID",
        "group_rank": "Rank", "support": "Support tickets", "survey": "Surveys", "review": "App reviews",
        "events_per_group": "Feedback events per group", "total_events": "Total feedback events",
        "pct_of_groups": "% of candidate groups", "share_of_grouped_events_pct": "% of grouped events",
    }
    panels = []
    for key, (title, note) in sections.items():
        summaries = []
        for i, (label, table) in enumerate(tables[key].items()):
            opened = " open" if i == 0 or label in {
                "Raw and cleaned reconciliation", "Pooled 0–100 frequency", "Support Spearman matrix",
                "Top 10 groups by rank", "Observed groups by event count", "By respondent role",
                "Days outside daily fences",
            } else ""
            view = table
            headers = {}
            if key == "merchants":
                headers = merchant_headers
                if label == "Matching sensitivity":
                    view = table.assign(mode=table["mode"].map(grouping_labels))
            if key == "satisfaction":
                headers = {**satisfaction_headers, "segment": label.removeprefix("By ").capitalize()}
                if label == "Overall standardized satisfaction":
                    view = table.drop(columns="segment")
                if label == "By instrument":
                    view = table.assign(segment=table.segment.map(instrument_labels))
                if label.startswith(instrument_breakdown_prefix):
                    dimension = label.removeprefix(instrument_breakdown_prefix)
                    headers = {"segment": dimension.capitalize(), "measure": "Score measure", "n": "Responses"}
                    view = table.assign(scale=table.measure.map(score_scales), measure=table.measure.map(instrument_labels))
                    view = view[["segment", "measure", "scale", "n", "mean", "median"]]
            view = view.rename(columns=lambda column: headers.get(column, str(column).replace("_", " ").capitalize()))
            title_text = escape(labels.get(label, label))
            description = escape(descriptions[label])
            observation = table_observations.get(label)
            interpretation = f'<p class="interpretation"><b>Interpretation</b> {escape(observation)}</p>' if observation else ""
            summaries.append(
                f'<details{opened}><summary>{title_text} <span class="table-size">({len(table):,} rows)</span></summary>'
                f'<p class="description"><b>Description</b> {description}</p>'
                f'<div class="scroll" role="region" aria-label="{title_text}" tabindex="0">'
                f'{view.to_html(index=False, border=0, escape=True, na_rep="")}</div>'
                f'{interpretation}</details>'
            )
        figures = charts.get(key, [])
        content = "".join(summaries)
        if figures:
            content = f'<div class="analysis-grid"><div>{content}</div><div>{"".join(figures)}</div></div>'
        panels.append(
            f'<section id="{key}"><h2>{escape(title)}</h2><p class="section-note">{escape(note)}</p>'
            f'{content}</section>'
        )
    overall = eda["synthesis_context"]["metrics"][0]
    start, end = eda["window"]
    destination.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lightspeed feedback · Full exploratory analysis</title>
<style>
:root {{ --ink:#1a3340; --muted:#44616c; --line:#d8e4e5; --brand:#146d72; --paper:#f1f6f6; }}
* {{ box-sizing:border-box; }} body {{ margin:0; color:var(--ink); background:var(--paper); font:16px/1.55 system-ui,sans-serif; }}
header {{ background:#123a41; color:white; padding:2.4rem max(1.2rem,calc((100vw - 74rem)/2)) 2rem; }}
h1 {{ font-size:clamp(1.8rem,4vw,2.8rem); line-height:1.13; margin:.3rem 0 .8rem; }}
header p {{ margin:.35rem 0; }} main {{ margin:auto; max-width:92rem; padding:1.1rem; }}
nav {{ display:flex; flex-wrap:wrap; gap:.5rem; margin-bottom:1rem; }}
nav a {{ padding:.35rem .6rem; border:1px solid #88a7ae; border-radius:.35rem; color:#124f57; background:white; }}
section {{ padding:1.15rem; background:white; border:1px solid var(--line); border-radius:.65rem; margin:0 0 1rem; }}
h2 {{ margin:.1rem 0; }} section p, figcaption {{ color:var(--muted); }}
.section-note {{ max-width:76ch; margin:.4rem 0 .85rem; }}
.analysis-grid {{ display:grid; grid-template-columns:minmax(0, 2fr) minmax(0, 1fr); gap:1rem; align-items:start; }}
figure {{ margin:.5rem 0 1rem; padding:.55rem; border:1px solid var(--line); border-radius:.35rem; }}
img {{ display:block; width:100%; height:auto; }} summary {{ cursor:pointer; font-weight:650; }}
figcaption {{ font-size:.91rem; }} figcaption p {{ margin:.3rem 0; }}
details {{ margin:.5rem 0; padding:.55rem .7rem; background:#f6fafa; border:1px solid var(--line); border-radius:.35rem; }}
.description,.interpretation {{ font-size:.91rem; margin:.55rem 0; }}
.interpretation {{ border-left:3px solid var(--brand); padding-left:.6rem; }}
.description b,.interpretation b,figcaption b,figcaption strong {{ color:var(--ink); }}
.table-size {{ font-size:.82rem; font-weight:400; color:var(--muted); }}
.scroll {{ overflow:auto; max-height:31rem; margin-top:.5rem; }} table {{ border-collapse:collapse; font-size:.88rem; width:100%; }}
th,td {{ text-align:left; border-bottom:1px solid var(--line); padding:.35rem .55rem; white-space:nowrap; }}
th {{ position:sticky; top:0; background:#e8f2f2; }} tbody tr:nth-child(even) {{ background:#f2f8f8; }}
#quality details:first-child td:last-child {{ min-width:8rem; white-space:normal; }}
.scroll:focus-visible,summary:focus-visible,nav a:focus-visible {{ outline:2px solid var(--brand); outline-offset:2px; }}
@media (max-width:900px) {{ .analysis-grid {{ grid-template-columns:1fr; }} }}
</style></head><body><header><p>{start} to {end}</p><h1>Lightspeed feedback exploratory analysis</h1>
<p><strong>{overall["value"]:.2f}/100</strong> overall satisfaction across <strong>{overall["denominator"]:,}</strong> scored responses</p>
</header><main><nav aria-label="Report sections">{links}</nav>{"".join(panels)}</main></body></html>""", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent  # defaults resolve here, so the script runs from any folder
    parser.add_argument("--metrics", type=Path, default=root / "outputs")
    parser.add_argument("--destination", type=Path, default=root)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    metrics = load_metrics(args.metrics)
    pilot_metrics = root / "pilot_metrics"
    if pilot_metrics.is_dir():
        metrics["historical_ai_coverage"] = load_metrics(pilot_metrics).get("ai_coverage")
    dashboard(metrics, args.destination / "dashboard.html")
    slides(metrics, args.destination / "Lightspeed_Feedback_Insights.pptx")


if __name__ == "__main__":
    main()
