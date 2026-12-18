import json

import pandas as pd
import streamlit as st

from app_data import SOURCES, metrics

m = metrics()
MONTHS = {"2026-09": "Sep", "2026-10": "Oct", "2026-11": "Nov"}


def nice(label: str) -> str:
    return str(label).replace("_", " ").capitalize()


channel = st.segmented_control(
    "Channel",
    ["all", *SOURCES],
    format_func=lambda key: "All sources" if key == "all" else SOURCES[key],
    default="all",
    required=True,
    key="channel",
    bind="query-params",
)
selected = list(SOURCES) if channel == "all" else [channel]
scope = "combined" if channel == "all" else channel
scope_name = "all sources" if channel == "all" else SOURCES[channel].lower()

# KPI row
coverage = m["ai_coverage"].set_index("source").loc[selected]
total, eligible, labeled = (int(coverage[c].sum()) for c in ("total", "eligible", "labeled"))
with st.container(horizontal=True):
    st.metric("Feedback events", f"{total:,}", border=True,
              help="Individual submissions in the September–November 2026 window.")
    st.metric("Eligible for AI", f"{eligible:,}", border=True,
              help="Events left after removing duplicates, automated tickets and low-information messages.")
    st.metric("AI-labeled events", f"{labeled:,}", border=True,
              help="Eligible events with a validated GenAI classification (prompt feedback-v4).")
    st.metric("Labeled share", f"{labeled / eligible:.1%}", border=True,
              help="AI-labeled events divided by eligible events.")

# Volume and themes
left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Feedback volume by month**")
    monthly = m["monthly"].pivot(index="month", columns="source", values="events")[selected]
    monthly = monthly.rename(index=MONTHS, columns=SOURCES).reset_index()
    st.echarts_chart(
        {
            "legend": {},
            "tooltip": {"trigger": "axis", "valueFormatter": "%,d events"},
            "dataset": {"source": monthly},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value"},
            "series": [{"type": "bar", "stack": "volume"} for _ in selected],
        },
        height=320,
        alt=f"Monthly feedback volume for {scope_name}, rising from September to November",
    )
    st.caption("Events are individual submissions from each channel.")

comparisons = m["ai_comparisons"]
in_scope = comparisons[
    comparisons.source.eq(scope)
    & comparisons.dimension.eq("source")
    & comparisons.segment.eq("all" if channel == "all" else channel)
]
with right, st.container(border=True, height="stretch"):
    st.markdown("**Primary themes in AI-labeled feedback**")
    themes = (in_scope[in_scope.measure.eq("primary_theme")][["label", "pct_of_labeled", "events"]]
              .assign(label=lambda d: d.label.map(nice)).sort_values("pct_of_labeled"))
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "%.1f%% of labeled events"},
            "dataset": {"source": themes},
            "xAxis": {"type": "value"},
            "yAxis": {"type": "category"},
            "series": [{"type": "bar", "encode": {"x": "pct_of_labeled", "y": "label"}}],
        },
        height=320,
        alt=f"Share of AI-labeled {scope_name} feedback by primary theme, "
            f"largest is {themes.iloc[-1].label.lower()}",
    )
    st.caption("Percent of labeled events in the selected channel. Each event has one primary theme.")

left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Sentiment in AI-labeled feedback**")
    order = ["negative", "mixed", "neutral", "positive"]
    sentiment = (in_scope[in_scope.measure.eq("sentiment")].set_index("label")
                 .reindex([s for s in order if s in set(in_scope.label)])
                 .reset_index()[["label", "pct_of_labeled", "events"]]
                 .assign(label=lambda d: d.label.map(nice)))
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "%.1f%% of labeled events"},
            "dataset": {"source": sentiment},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value"},
            "series": [{"type": "bar", "encode": {"x": "label", "y": "pct_of_labeled"},
                        "label": {"show": True, "position": "top", "formatter": "{@pct_of_labeled}%"}}],
        },
        height=300,
        alt=f"Sentiment of AI-labeled {scope_name} feedback by share of labeled events",
    )
with right, st.container(border=True, height="stretch"):
    st.markdown("**AI coverage by channel**")
    table = m["ai_coverage"][["source", "eligible", "unique_pairs", "labeled", "abstained", "failed", "reviewed"]]
    st.dataframe(
        table.assign(source=table.source.map(SOURCES)),
        hide_index=True,
        column_config={
            "source": "Channel", "eligible": "Eligible events", "unique_pairs": "Distinct inputs",
            "labeled": "Labeled", "abstained": "Abstained", "failed": "Failed validation",
            "reviewed": "Human-reviewed",
        },
        alt="AI classification coverage and validation results by channel",
    )
    st.caption(
        "Model gpt-5.4-mini-2026-03-17, prompt feedback-v4. Identical redacted texts are classified once "
        "(distinct inputs) and mapped back to every event. Human QA of the full run is pending."
    )

# Stakeholder actions
with st.container(border=True):
    st.markdown("**Evidence-backed stakeholder actions**")
    actions = m["ai_stakeholder_actions"]
    if actions.empty:
        st.info("Actions appear after recurring themes pass validation.")
    else:
        basis = "GenAI ranked" if actions.selection_basis.eq("llm_ranked").all() else "Python screened"
        st.caption(f"{basis} the findings using verified metrics and reported operational impact. "
                   "These are hypotheses to investigate, not confirmed root causes.")
        for row in actions.to_dict("records"):
            with st.container(border=True):
                st.markdown(f"**{row['owner']} · {nice(row['issue'])}**")
                breakdown = ", ".join(f"{SOURCES.get(e['source'], e['source'])} {e['adverse_events']}/{e['labeled_events']}"
                                      for e in json.loads(row["source_breakdown"]))
                st.markdown(
                    f"{row['adverse_events']:,} of {row['labeled_events']:,} labeled events reported an adverse "
                    f"impact, across {row['distinct_adverse_pairs']:,} distinct inputs ({breakdown})."
                )
                st.table(
                    {
                        "Interpretation to test": row["hypothesis_to_test"],
                        "Proposed investigation": row["proposed_action"],
                        "Independent evidence needed": row["evidence_needed"],
                    },
                    border="horizontal",
                    alt=f"Hypothesis, investigation and evidence needed for {nice(row['issue']).lower()}",
                )
    trends = m["ai_theme_trends"]
    changes = trends[trends.source.eq("combined") & trends.signal.isin(["newly_observed", "increasing_share"])]
    if not changes.empty:
        st.markdown("**Changes in labeled feedback**")
        changes = changes.sort_values(["month", "change_pp"], ascending=False).head(5)
        st.dataframe(
            changes[["month", "label", "events", "labeled_events", "previous_labeled_events", "change_pp", "signal"]]
            .assign(label=lambda d: d.label.map(nice), signal=lambda d: d.signal.map(nice)),
            hide_index=True,
            column_config={
                "month": "Month", "label": "Theme or tag", "events": "Events",
                "labeled_events": "Labeled events", "previous_labeled_events": "Labeled, previous month",
                "change_pp": st.column_config.NumberColumn("Change (pp)", format="%+.1f"), "signal": "Signal",
            },
            alt="Largest increases in theme and tag shares versus the previous month",
        )
    st.caption("ARR, realized losses, confirmed churn and regulatory findings require additional data.")

# Channel and operational views
left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Low app ratings rose over the quarter**")
    rates = m["review_by_month"].assign(month=lambda d: d.month.map(MONTHS))
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "%.1f%% of ratings"},
            "dataset": {"source": rates[["month", "low_pct", "low_1_2", "valid_n"]]},
            "xAxis": {"type": "category"},
            "yAxis": {"type": "value", "min": 0},
            "series": [{"type": "line", "encode": {"x": "month", "y": "low_pct"},
                        "label": {"show": True, "formatter": "{@low_pct}%"}}],
        },
        height=260,
        alt="Share of 1 to 2 star app reviews rose from 29.8 percent in September to 46.1 percent in November",
    )
    st.caption("Share of reviews rated 1–2 stars. Compare iOS rollout exposure and telemetry before "
               "attributing the shift to a version.")
with right, st.container(border=True, height="stretch"):
    st.markdown("**Channel scorecards**")
    scores = m["score_summary"].set_index("score_type")
    with st.container(horizontal=True):
        st.metric("NPS", f"{scores.at['nps', 'value']:+.1f}", border=True,
                  help=f"{int(scores.at['nps', 'valid_n']):,} survey responses. A point score from -100 to +100.")
        st.metric("CSAT 4–5", f"{scores.at['csat', 'value']:.1f}%", border=True,
                  help=f"{int(scores.at['csat', 'valid_n']):,} CSAT responses scoring 4 or 5.")
        st.metric("App ratings 4–5", f"{scores.at['rating', 'value']:.1f}%", border=True,
                  help=f"{int(scores.at['rating', 'valid_n']):,} App Store ratings of 4 or 5 stars.")
    st.caption("Each channel measures something different, so compare each against its own baseline.")

left, right = st.columns(2)
with left, st.container(border=True, height="stretch"):
    st.markdown("**Largest support categories**")
    categories = m["ticket_categories"].sort_values("events").tail(8)
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "valueFormatter": "%,d tickets"},
            "dataset": {"source": categories},
            "xAxis": {"type": "value"},
            "yAxis": {"type": "category"},
            "series": [{"type": "bar", "encode": {"x": "events", "y": "ticket_category"}}],
        },
        height=60 + 22 * len(categories) + 60,
        alt=f"Support tickets by category, largest is {categories.iloc[-1].ticket_category}",
    )
    st.caption("Category volume and ticket priority measure different things from merchant-reported severity.")
with right, st.container(border=True, height="stretch"):
    st.markdown("**Merchant linkage sensitivity**")
    linkage = m["merchant_comparison"][["mode", "observed_groups", "multi_channel", "three_channel", "multi_channel_pct"]]
    st.dataframe(
        linkage.assign(mode=linkage["mode"].replace({
            "enabled": "Exact LS/POS cores", "disabled": "LS and POS separate",
            "five_digit": "Five-digit candidate keys", "official": "Official crosswalk"})),
        hide_index=True,
        column_config={
            "mode": "Grouping rule", "observed_groups": "Observed groups", "multi_channel": "Multi-channel",
            "three_channel": "All 3 channels",
            "multi_channel_pct": st.column_config.NumberColumn("Multi-channel %", format="%.1f%%"),
        },
        alt="How many merchant groups span several channels under each ID-matching rule",
    )
    st.caption("Overlap depends strongly on the matching rule. Confirm ID namespaces with the merchant-data owner.")

with st.container(border=True):
    st.markdown("**eCommerce synchronization complaints by onboarding cohort**")
    sync = m["ecommerce_sync_by_cohort"]
    st.dataframe(
        sync,
        hide_index=True,
        column_config={
            "onboarding_cohort": "Onboarding cohort", "support_tickets": "Support tickets",
            "sync_complaint_tickets": "Sync complaints", "observed_affected_merchants": "Merchant IDs",
            "sync_tickets_excluding_marked_duplicates": "Excluding duplicates",
            "variant_sync_tickets": "Variant/SKU tickets", "variant_sync_observed_merchant_ids": "Variant merchant IDs",
            "sync_share_of_cohort_support_pct": st.column_config.NumberColumn("Share of cohort tickets", format="%.2f%%"),
            "share_of_all_sync_complaints_pct": st.column_config.NumberColumn("Share of all sync complaints", format="%.2f%%"),
        },
        alt="Synchronization complaints concentrate in the September 2026 migration batch 09B",
    )
    st.caption("Shares use support tickets as the denominator. Merchant IDs are distinct observed support ID tokens.")

st.caption(
    "Source: shareable aggregates in outputs_v4_full/, produced by pipeline.py. "
    "The app reads committed results only and makes no API calls."
)
