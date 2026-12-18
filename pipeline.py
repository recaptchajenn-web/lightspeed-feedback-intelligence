"""Normalize the three feedback exports and generate auditable reports."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent  # CLI defaults resolve here, so the scripts run from any folder
START, END = "2026-09-01", "2026-11-30"
KEY = ["source", "source_record_id"]
REVIEW_COLUMNS = KEY + [
    "original_merchant_id", "feedback_text", "original_date", "original_time_utc", "feedback_date",
    "ticket_resolution", "ticket_category", "ticket_priority", "platform", "app_version", "plan_tier",
    "register_count", "onboarding_cohort", "submission_source", "source_export", "date_status",
    "support_marked_duplicate", "support_duplicate_status", "support_automated_closure", "text_language_hint",
    "original_score", "score_type", "standardized_score_0_100", "product_area", "respondent_role",
    "score_status", "reviewer_locale", "merchant_id_format", "merchant_numeric_core",
    "proposed_standardized_merchant_id", "merchant_match_status",
]
COMMON = {"merchant_id": "original_merchant_id"}
SOURCES = {
    "support": ("support_tickets", ".json", COMMON | {
        "ticket_id": "source_record_id", "created_at": "original_date",
        "description": "feedback_text", "resolution": "ticket_resolution",
        "category": "ticket_category", "priority": "ticket_priority",
        **{f"metadata.{name}": name for name in
           ("platform", "app_version", "plan_tier", "register_count",
            "onboarding_cohort", "submission_source")},
    }),
    "survey": ("surveys", ".csv", COMMON | {
        "survey_id": "source_record_id", "survey_date": "original_date",
        "feedback_text": "feedback_text", "score": "original_score", **{
            name: name for name in ("survey_type", "product_area", "respondent_role")},
    }),
    "review": ("app_store_reviews", ".csv", COMMON | {
        "review_id": "source_record_id", "date": "original_date",
        "review_text": "feedback_text", "rating": "original_score", **{
            name: name for name in ("platform", "app_version", "reviewer_locale")},
    }),
}
SCALES = {"nps": (0, 10), "csat": (1, 5), "rating": (1, 5)}
FORMATS = {"LS-": r"LS-(\d+)", "LS_": r"LS_(\d+)", "L_": r"L_(\d+)", "POS": r"(\d+)-POS",
           "bare": r"(\d+)", "M-": r"M-(\d+)"}
AUTO_REPLY = r"^\s*(?:\[auto[ -]?reply\]|\[automated response\]|automatic reply:)"
ACKNOWLEDGEMENT_ONLY = (
    r"(?:n\s*/?\s*a|not applicable|none|no comments?|no feedback|nothing to add|"
    r"ok(?:ay)?|thanks|thank you|merci|gracias)[\s.!?]*"
    r"|thanks!! that fixed it, you can close this ticket now\.?"
    r"|got it, appreciate the quick link! all set on our end\.?"
)
SIGNALS = {
    "Checkout": r"\b(?:checkout|encaissement|caisse|cobro|caja)\b",
    "Payments": r"\b(?:payment|payments|payouts?|paiements?|pagos?|settlements?|card reader)\b",
    "Hardware": r"\b(?:printers?|scanners?|bluetooth|imprimantes?|impresoras?)\b",
    "Performance": r"\b(?:freez\w+|froze\w*|crash\w*|sluggish|lagg\w*|timeouts?|figé\w*|se congela)\b",
    "Inventory": r"\b(?:inventory|stock|catalog\w*|inventario|stocks)\b",
}
LANGUAGE = {
    "fr": r"\b(?:bonjour|nous|depuis|notre|très|avec|équipe|fonctionne|caisses?)\b",
    "es": r"\b(?:hola|desde|nuestro|nuestra|pero|mucho|tienda|funciona|quiero|siempre)\b",
    "en": r"\b(?:the|our|with|since|when|from|they|have|works)\b",
}


def read_csv(path):
    return pd.read_csv(path, dtype="string", keep_default_na=False)


def load_support_tickets(path):
    with path.open(encoding="utf-8") as stream:
        return pd.json_normalize(json.load(stream)).astype("string")


def load_surveys(path):
    return read_csv(path)


def load_app_reviews(path):
    return read_csv(path)


READERS = {"support": load_support_tickets, "survey": load_surveys, "review": load_app_reviews}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ingest(directory):
    frames = {}
    for source, (stem, extension, mapping) in SOURCES.items():
        matches = [p for p in directory.glob(f"{stem}*{extension}")
                   if re.fullmatch(re.escape(stem) + r"(?:\s*\(\d+\))?" + re.escape(extension), p.name)]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {stem}{extension} under {directory}")
        path = matches[0]
        frame = READERS[source](path)
        if missing := set(mapping) - set(frame.columns):
            raise ValueError(f"{source} missing required columns: {sorted(missing)}")
        frames[source] = (frame, path)
    return frames


def blank_to_na(series):
    return series.astype("string").str.strip().replace("", pd.NA)


def analytical_exclusion_reason(feedback):
    """Give each excluded event one reason, counting duplicates first."""
    text = blank_to_na(feedback.feedback_text)
    no_information = (
        ~text.str.contains(r"[^\W_]", na=False)
        | text.str.fullmatch(ACKNOWLEDGEMENT_ONLY, case=False, na=False)
    )
    automated = (
        feedback.support_automated_closure.astype("string").str.casefold().eq("true").fillna(False)
        | text.str.match(AUTO_REPLY, case=False, na=False)
    )
    duplicate = feedback.duplicated() | feedback.support_duplicate_status.isin(
        ["flagged_duplicate", "missed_duplicate"]
    )
    return (
        pd.Series(pd.NA, index=feedback.index, dtype="string")
        .mask(no_information, "no_useful_text")
        .mask(automated, "automated_ticket")
        .mask(duplicate, "duplicate_record")
    )


def export_analytical_data(cleaned, path):
    retained = cleaned.loc[analytical_exclusion_reason(cleaned).isna()]
    if retained.duplicated(KEY).any():
        raise ValueError("Conflicting source record keys in analytical feedback")
    retained.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\r\n")


def classify_support(events, utc):
    """Keep source-flagged duplicates and identify later repeats within 90 seconds."""
    source_flag = events.ticket_resolution.str.contains(
        r"^merged as duplicate submission", case=False, na=False
    )
    candidates = events.assign(
        timestamp=utc,
        merchant_token=blank_to_na(events.original_merchant_id).str.upper().str.replace(r"^LS_", "LS-", regex=True),
        message=events.feedback_text.str.casefold(),
    ).dropna(subset=["timestamp", "merchant_token", "message"]).sort_values(["timestamp", "source_record_id"])
    gap = candidates.groupby(
        ["merchant_token", "message", "submission_source", "ticket_category"], dropna=False
    ).timestamp.diff().dt.total_seconds()
    repeat = events.index.isin(gap.index[gap.ge(0) & gap.lt(90)])
    events["support_marked_duplicate"] = source_flag | repeat
    events["support_duplicate_status"] = (
        pd.Series("not_flagged", index=events.index, dtype="string")
        .mask(repeat, "missed_duplicate").mask(source_flag, "flagged_duplicate")
    )
    events["support_automated_closure"] = (
        events.ticket_resolution.str.contains(r"closed automated reply", case=False, na=False)
        | events.feedback_text.str.match(AUTO_REPLY, case=False, na=False)
    )


def normalize(source, frame, path):
    mapping = SOURCES[source][2]
    frame = frame.copy().replace(r"^\s*$", pd.NA, regex=True)
    exact = int(frame.duplicated().sum())
    frame = frame.drop_duplicates()
    events = frame[list(mapping)].rename(columns=mapping).assign(source=source, source_export=path.name)
    events["source_record_id"] = blank_to_na(events["source_record_id"])
    if events["source_record_id"].isna().any() or events["source_record_id"].duplicated().any():
        raise ValueError(f"{source}: missing or conflicting event keys after exact deduplication")
    events["feedback_text"] = blank_to_na(events["feedback_text"]).str.replace(r"\s+", " ", regex=True)
    for name in set(events) - {"original_merchant_id", "original_date", "source_record_id", "feedback_text"}:
        events[name] = blank_to_na(events[name])
    raw_date = events.original_date.str.strip()
    date_part = raw_date.str.extract(r"^(\d{4}[-/]\d{2}[-/]\d{2})(?=$|[ T])")[0].str.replace("/", "-")
    slash = pd.to_datetime(raw_date.where(raw_date.str.fullmatch(r"\d{2}/\d{2}/\d{4}", na=False)),
                           format="%m/%d/%Y", errors="coerce")
    # Report source calendar dates, preserving local dates in offset-bearing timestamps.
    local = pd.to_datetime(date_part, format="%Y-%m-%d", errors="coerce")
    timestamps = raw_date.str.contains(r"[ T]", na=False)
    parsed_timestamps = pd.to_datetime(raw_date.where(timestamps), format="mixed", utc=True, errors="coerce")
    local = local.mask(timestamps & parsed_timestamps.isna())
    # Parse explicit offsets and treat timestamps with no offset as UTC.
    utc = parsed_timestamps.where(raw_date.str.contains(r"[ T]\d{2}:\d{2}", na=False))
    events["original_time_utc"] = utc.dt.strftime("%H:%M:%S").astype("string")
    events["feedback_date"] = local.fillna(slash).dt.strftime("%Y-%m-%d").astype("string")
    events["date_status"] = "valid"
    events.loc[events.feedback_date.isna(), "date_status"] = "invalid_or_missing"
    events.loc[events.feedback_date.notna() & ~events.feedback_date.between(START, END), "date_status"] = "outside_window"
    if source == "survey":
        events["survey_type"] = events.survey_type.str.lower()
        events["score_type"] = events.survey_type
    elif source == "review":
        events["score_type"] = "rating"
    if "original_score" in events:
        value = pd.to_numeric(events.original_score, errors="coerce")
        valid = pd.Series(False, index=events.index)
        for typ, (low, high) in SCALES.items():
            valid |= (events.score_type.eq(typ) & value.between(low, high) & value.mod(1).eq(0)).fillna(False)
        events["score"] = value.where(valid).astype("Int64")
        lower = events.score_type.map({kind: low for kind, (low, _) in SCALES.items()})
        span = events.score_type.map({kind: high - low for kind, (low, high) in SCALES.items()})
        events["standardized_score_0_100"] = ((events.score - lower) * 100 / span).astype("Float64")
        if source == "survey":
            events["standardized_survey_score_0_100"] = events["standardized_score_0_100"]
        events["score_status"] = "invalid"
        events.loc[valid, "score_status"] = "valid"
        events.loc[events.original_score.isna(), "score_status"] = "missing"
    if source == "support":
        events["ticket_priority"] = events.ticket_priority.str.lower()
        events["register_count"] = pd.to_numeric(events.register_count, errors="coerce").astype("Int64")
        classify_support(events, utc)
    events["text_language_hint"] = language_hints(events.feedback_text)
    return events, exact


def language_hints(text):
    hits = pd.DataFrame({lang: text.str.contains(pattern, case=False, regex=True, na=False)
                         for lang, pattern in LANGUAGE.items()})
    # Conservative lexical hints for sampling, not definitive language labels.
    result = pd.Series("unknown", index=text.index, dtype="string")
    for lang in LANGUAGE:
        result.loc[hits[lang] & hits.sum(axis=1).eq(1)] = lang
    result.loc[hits.sum(axis=1).gt(1)] = "ambiguous"
    return result.mask(text.isna(), "no_text")


def match_merchants(events, provisional=True, crosswalk=None):
    result = events.copy()
    token = blank_to_na(result.original_merchant_id).str.upper()
    result["normalized_merchant_token"] = token
    result["merchant_id_format"] = "unrecognized"
    result.loc[token.isna(), "merchant_id_format"] = "missing"
    result["merchant_numeric_core"] = pd.Series(pd.NA, index=result.index, dtype="string")
    merchant = pd.Series(pd.NA, index=result.index, dtype="string")
    status = pd.Series("unresolved", index=result.index, dtype="string").mask(token.isna(), "missing")
    for fmt, pattern in FORMATS.items():
        core = token.str.extract(f"^{pattern}$")[0]
        has_core = core.notna()
        result.loc[has_core, "merchant_id_format"] = fmt
        result.loc[has_core, "merchant_numeric_core"] = core[has_core]
        if fmt in {"LS-", "LS_", "POS", "bare"}:
            prefix = {"LS-": "LS-", "LS_": "LS-", "POS": "POS-", "bare": "BARE-"}[fmt]
            merchant.loc[has_core] = prefix + core[has_core]
            status.loc[has_core] = "bare_exact_only" if fmt == "bare" else "recognized_format"

    ls_mask = result.merchant_id_format.isin(["LS-", "LS_"])
    pos_mask = result.merchant_id_format.eq("POS")
    overlap = set(result.loc[ls_mask, "merchant_numeric_core"]) & set(result.loc[pos_mask, "merchant_numeric_core"])
    candidates = (ls_mask | pos_mask) & result.merchant_numeric_core.isin(overlap)
    if provisional:
        merchant.loc[candidates] = "LS-" + result.loc[candidates, "merchant_numeric_core"]
        status.loc[candidates] = "provisional_ls_pos"
    else:
        status.loc[candidates] = "ls_pos_separate"
    # An authoritative crosswalk replaces automatic linkage for all records.
    if crosswalk is not None:
        official = crosswalk.set_index(["source", "original_merchant_id"])["official_merchant_id"]
        joined = pd.MultiIndex.from_frame(result[["source", "original_merchant_id"]]).map(official)
        merchant = pd.Series(joined, index=result.index, dtype="string")
        status = status.where(token.isna(), "unresolved").mask(merchant.notna(), "official")
    result["proposed_standardized_merchant_id"] = merchant
    result["merchant_match_status"] = status
    return result


def group_five_digit_cores(events):
    """Use the five-digit candidate key while preserving the original core."""
    core = events.merchant_numeric_core
    five_digits = core.str.replace(r"^0(?=[0-9]{5}$)", "", regex=True)
    eligible = five_digits.str.fullmatch(r"[0-9]{5}", na=False)
    key = ("LS-" + five_digits).where(eligible)
    family = events.merchant_id_format.replace({"LS-": "LS", "LS_": "LS", "L_": "LS"}).astype("string")
    variants = (family + ":" + core).groupby(key).transform("nunique")
    status = pd.Series("unresolved", index=events.index, dtype="string")
    status = status.mask(events.merchant_id_format.eq("missing"), "missing")
    status = status.mask(eligible, "recognized_format")
    status = status.mask(eligible & events.merchant_id_format.eq("bare"), "bare_exact_only")
    status = status.mask(eligible & variants.gt(1), "provisional_numeric_core")
    return events.assign(proposed_standardized_merchant_id=key, merchant_match_status=status)


def tabulate(df, columns):
    return df.groupby(columns, dropna=False, observed=True).size().rename("events").reset_index()


def score_summary(data):
    rows = []
    for kind in SCALES:
        subset = data[data.score_type.eq(kind)]
        scores = subset.score.dropna()
        n = len(scores)
        if kind == "nps":
            numerator = int(scores.ge(9).sum() - scores.le(6).sum())
            stat = "NPS"
        else:
            numerator = int(scores.ge(4).sum())
            stat = "CSAT 4–5 (%)" if kind == "csat" else "App ratings 4–5 (%)"
        rows.append({"score_type": kind, "metric": stat, "valid_n": n, "events": len(subset),
                     "numerator": numerator, "value": round(numerator * 100 / n, 2) if n else None,
                     "mean": round(float(scores.mean()), 3) if n else None,
                     "low_1_2": int(scores.le(2).sum()) if kind != "nps" else None})
    return pd.DataFrame(rows)


def group_scores(data, score_type, keys):
    subset = data[data.score_type.eq(score_type) & data.score.notna()].dropna(subset=keys).copy()
    subset["low_1_2"] = subset.score.le(2)
    out = subset.groupby(keys).agg(valid_n=("score", "size"), mean=("score", "mean"),
                                   low_1_2=("low_1_2", "sum")).reset_index()
    out["low_pct"] = (100 * out.low_1_2 / out.valid_n).round(2)
    return out


def merchant_counts(data, mode):
    linked = data.dropna(subset=["proposed_standardized_merchant_id"])
    key = "proposed_standardized_merchant_id"
    sizes = linked.groupby(key).source.nunique()
    return {"mode": mode, "events": len(data), "grouped_events": len(linked),
            "ungrouped_events": len(data) - len(linked), "observed_groups": len(sizes),
            "multi_channel": int(sizes.ge(2).sum()), "three_channel": int(sizes.eq(3).sum()),
            "multi_channel_pct": round(100 * sizes.ge(2).mean(), 2) if len(sizes) else None}


def overlap_report(events):
    with_core = events.dropna(subset=["merchant_numeric_core"])
    sets = {name: set(block.merchant_numeric_core) for name, block in with_core.groupby("merchant_id_format")}
    return pd.DataFrame([{"left_format": left, "right_format": right,
                          "left_cores": len(a), "right_cores": len(b), "shared_cores": len(a & b)}
                         for left, a in sets.items() for right, b in sets.items() if left < right])


def overlap_field(events, field):
    ls = events[events.merchant_id_format.isin(["LS-", "LS_"])]
    pos = events[events.merchant_id_format.eq("POS")]
    if field == "text_language_hint":
        ls, pos = [df[df[field].isin(["en", "fr", "es"])] for df in (ls, pos)]
    a, b = [df.dropna(subset=[field]).groupby("merchant_numeric_core")[field].agg(set) for df in (ls, pos)]
    shared = a.index.intersection(b.index)
    return {"field": field, "comparable_cores": len(shared),
            "at_least_one_shared_value": sum(bool(a[k] & b[k]) for k in shared),
            "disjoint_value_sets": sum(not (a[k] & b[k]) for k in shared)}


def overlap_context(events):
    return pd.DataFrame([overlap_field(events, field) for field in
                         ("platform", "app_version", "text_language_hint")])


def investigate_spikes(data):
    daily = tabulate(data, ["source", "feedback_date"])
    rows = []
    for source, counts in daily.groupby("source"):
        calendar = pd.date_range(START, END).strftime("%Y-%m-%d")
        median = float(counts.set_index("feedback_date").events.reindex(calendar, fill_value=0).median())
        peak = counts.sort_values(["events", "feedback_date"], ascending=[False, True]).iloc[0]
        group = data[data.source.eq(source) & data.feedback_date.eq(peak.feedback_date)]
        key = group.proposed_standardized_merchant_id.value_counts()
        rows.append({"source": source, "peak_date": peak.feedback_date, "peak_events": int(peak.events),
                     "median_daily": median, "grouped_events": int(key.sum()), "observed_groups": len(key),
                     "max_events_one_group": int(key.max()) if len(key) else 0,
                     "largest_ticket_category": group.ticket_category.mode().iat[0]
                     if group.ticket_category.notna().any() else None})
    return pd.DataFrame(rows)


def score_comment_signal(events):
    """Flag strong opposition between a native score and validated text sentiment."""
    high = events.score.ge(4).where(events.score_type.ne("nps"), events.score.ge(9))
    low = events.score.le(2).where(events.score_type.ne("nps"), events.score.le(6))
    paired = events.score.notna() & events.ai_status.eq("validated")
    signal = pd.Series("not_comparable", index=events.index, dtype="string")
    signal.loc[paired] = "no_strong_mismatch"
    signal.loc[paired & events.sentiment.isin(["mixed", "unclear"])] = "ambiguous_text"
    signal.loc[paired & high & events.sentiment.eq("negative")] = "high_score_negative_text"
    signal.loc[paired & low & events.sentiment.eq("positive")] = "low_score_positive_text"
    return signal


def issue_counts(labels):
    """Named semantic issues and tone, counted once per event within each measure."""
    columns = {
        "primary_theme": "theme", "sentiment": "sentiment", "evidence_type": "evidence_type",
        "actionability": "actionability", "emotional_cue": "emotional_cue",
        "emotional_intensity": "emotional_intensity", "sarcasm": "sarcasm",
    }
    for measure, column in columns.items():
        yield measure, labels[column]
    yield "issue_tag", labels.issue_tags.map(json.loads).explode().dropna()
    yield "subtheme", labels.subthemes.map(json.loads).map(
        lambda values: sorted({" ".join(value.casefold().split()) for value in values})
    ).explode().dropna()


def compare_feedback(eligible):
    comparisons = []
    dimensions = ("respondent_role", "onboarding_cohort", "plan_tier", "product_area",
                  "ticket_category", "platform", "app_version", "month")
    blocks = [("combined", "source", "all", eligible)]
    blocks.extend(("combined", "month", value, block) for value, block in eligible.groupby("month"))
    for source, channel in eligible.groupby("source"):
        blocks.append((source, "source", source, channel))
        for dimension in dimensions:
            blocks.extend((source, dimension, value, block) for value, block in channel.groupby(dimension))
        migration = channel.loc[channel.onboarding_cohort.str.startswith("legacy_mig_", na=False)]
        blocks.extend((source, "migration_batch", value, block) for value, block in
                      migration.groupby("onboarding_cohort"))

    monthly_coverage = {}
    for source, dimension, value, block in blocks:
        labels = block.loc[block.ai_status.eq("validated")]
        denominators = {
            "labeled_events": len(labels), "eligible_events": len(block),
            "labeled_inputs": labels.classification_id.nunique(), "eligible_inputs": block.classification_id.nunique(),
            "coverage_pct": round(100 * len(labels) / len(block), 2) if len(block) else 0,
        }
        if dimension == "month":
            monthly_coverage[(source, value)] = denominators
        if labels.empty:
            continue
        grouped = list(issue_counts(labels))
        if dimension in {"onboarding_cohort", "migration_batch"}:
            tags = labels.issue_tags.map(json.loads)
            context = "migration" if dimension == "migration_batch" else "onboarding"
            subset = labels.loc[tags.map(lambda values: context in values)]
            grouped.extend((f"{context}_{measure}", values)
                           for measure, values in issue_counts(subset)
                           if measure in {"primary_theme", "subtheme", "sentiment"})
        for measure, values in grouped:
            counts = values.groupby(values).agg("size")
            distinct = labels.classification_id.reindex(values.index).groupby(values).nunique()
            for label, count in counts.items():
                comparisons.append({
                    "source": source, "dimension": dimension, "segment": value, "measure": measure,
                    "label": label, "events": count, "distinct_inputs": distinct[label], **denominators,
                    "pct_of_labeled": round(100 * count / len(labels), 2),
                    "small_labeled_group": len(labels) < 10,
                })
    columns = ["source", "dimension", "segment", "measure", "label", "events", "distinct_inputs",
               "labeled_events", "eligible_events", "labeled_inputs", "eligible_inputs",
               "pct_of_labeled", "coverage_pct", "small_labeled_group"]
    return pd.DataFrame(comparisons, columns=columns), monthly_coverage


def theme_trends(comparisons, coverage):
    """Compare adjacent months, zero-filling absent labels within a covered group."""
    months = comparisons.loc[comparisons.dimension.eq("month") &
                             comparisons.measure.isin(["primary_theme", "issue_tag", "sentiment"])]
    rows = []
    for (source, measure, label), group in months.groupby(["source", "measure", "label"]):
        matches = group.set_index("segment")
        for (channel, month), denominators in sorted(coverage.items()):
            if channel != source:
                continue
            previous_month = str(pd.Period(month, freq="M") - 1)
            previous = coverage.get((source, previous_month))
            current_n = denominators["labeled_events"]
            previous_n = previous["labeled_events"] if previous else 0
            hits = int(matches.at[month, "events"]) if month in matches.index else 0
            previous_hits = int(matches.at[previous_month, "events"]) if previous_month in matches.index else 0
            inputs = int(matches.at[month, "distinct_inputs"]) if month in matches.index else 0
            current_share = 100 * hits / current_n if current_n else None
            previous_share = 100 * previous_hits / previous_n if previous_n else None
            change = round(current_share - previous_share, 2) if current_n and previous_n else None
            comparable = (previous and min(current_n, previous_n) >= 10
                          and min(denominators["coverage_pct"], previous["coverage_pct"]) >= 80)
            signal = "insufficient_coverage"
            if comparable:
                signal = "no_screening_signal"
                if measure != "sentiment" and inputs >= 2 and hits >= 3:
                    if previous_hits == 0:
                        signal = "newly_observed"
                    elif change >= 5:
                        signal = "increasing_share"
            rows.append({"source": source, "month": month, "measure": measure, "label": label,
                         "events": hits, "distinct_inputs": inputs, **denominators,
                         "previous_events": previous_hits if previous else None,
                         "previous_labeled_events": previous_n if previous else None,
                         "previous_eligible_events": previous["eligible_events"] if previous else None,
                         "pct_of_labeled": round(current_share, 2) if current_share is not None else None,
                         "previous_pct_of_labeled": round(previous_share, 2) if previous_share is not None else None,
                         "change_pp": change, "signal": signal})
    return pd.DataFrame(rows, columns=["source", "month", "measure", "label", "events", "distinct_inputs",
                                       "labeled_events", "eligible_events", "labeled_inputs", "eligible_inputs",
                                       "coverage_pct", "previous_events", "previous_labeled_events",
                                       "previous_eligible_events", "pct_of_labeled", "previous_pct_of_labeled",
                                       "change_pp", "signal"])


def theme_satisfaction(labeled):
    """Compare scores within instruments. Test exploratory differences on distinct inputs."""
    from scipy.stats import mannwhitneyu

    paired = labeled.loc[labeled.standardized_score_0_100.notna() & labeled.theme.ne("unclear")]
    rows = []
    segments = [("all", source, score_type, block) for (source, score_type), block in
                paired.groupby(["source", "score_type"])]
    segments.extend((value, source, score_type, block) for (source, score_type, value), block in
                    paired.groupby(["source", "score_type", "product_area"]))
    for segment, source, score_type, block in segments:
        for theme, group in block.groupby("theme"):
            rest = block.loc[block.theme.ne(theme)]
            if rest.empty:
                continue
            group_inputs = group.groupby("classification_id").score.median().astype(float)
            rest_inputs = rest.groupby("classification_id").score.median().astype(float)
            p_value = None
            if min(len(group_inputs), len(rest_inputs)) >= 10:
                p_value = mannwhitneyu(group_inputs, rest_inputs, alternative="two-sided").pvalue
            rows.append({
                "source": source, "score_type": score_type, "product_area": segment, "primary_theme": theme,
                "theme_scored_events": len(group), "other_scored_events": len(rest),
                "theme_scored_inputs": len(group_inputs), "other_scored_inputs": len(rest_inputs),
                "theme_mean_0_100": round(float(group.standardized_score_0_100.mean()), 2),
                "other_mean_0_100": round(float(rest.standardized_score_0_100.mean()), 2),
                "mean_difference_0_100": round(float(
                    group.standardized_score_0_100.mean() - rest.standardized_score_0_100.mean()), 2),
                "theme_median_native": float(group.score.median()), "other_median_native": float(rest.score.median()),
                "theme_native_distribution": json.dumps({int(k): int(v) for k, v in group.score.value_counts().sort_index().items()}),
                "other_native_distribution": json.dumps({int(k): int(v) for k, v in rest.score.value_counts().sort_index().items()}),
                "exploratory_p": p_value,
            })
    result = pd.DataFrame(rows, columns=[
        "source", "score_type", "product_area", "primary_theme", "theme_scored_events", "other_scored_events",
        "theme_scored_inputs", "other_scored_inputs", "theme_mean_0_100", "other_mean_0_100",
        "mean_difference_0_100", "theme_median_native", "other_median_native", "theme_native_distribution",
        "other_native_distribution", "exploratory_p",
    ])
    result["exploratory_adjusted_p"] = (result.exploratory_p * result.exploratory_p.count()).clip(upper=1)
    return result


def potential_new_issues(labeled):
    """Flag recurring specific other-theme subthemes for private review."""
    other = labeled.loc[labeled.theme.eq("other") &
                        labeled.actionability.isin(["investigable", "specific_needs_context"])]
    rows = []
    for measure, values in issue_counts(other):
        if measure != "subtheme":
            continue
        for label, members in values.groupby(values):
            events = other.loc[members.index]
            count = events.classification_id.nunique()
            if count >= 2:
                rows.append({"proposed_subtheme": label, "feedback_events": len(events), "distinct_inputs": count,
                             "first_observed": events.feedback_date.min(), "last_observed": events.feedback_date.max(),
                             "sources": ", ".join(sorted(events.source.unique())),
                             "representative_evidence": events.evidence.iloc[0],
                             "event_refs": event_references(events), "status": "review_required"})
    return pd.DataFrame(rows, columns=["proposed_subtheme", "feedback_events", "distinct_inputs", "first_observed",
                                       "last_observed", "sources",
                                       "representative_evidence", "event_refs", "status"])


def hybrid_metrics(events, reviewed_ids=()):
    eligible = events.loc[events.classification_id.notna()]
    labeled = eligible.loc[eligible.ai_status.eq("validated")]
    coverage_rows = []
    for source, block in events.groupby("source"):
        candidate = eligible.loc[eligible.source.eq(source)]
        statuses = candidate.ai_status.value_counts()
        pairs = candidate.drop_duplicates("classification_id")
        pair_statuses = pairs.ai_status.value_counts()
        submitted = ("validated", "failed", "abstained")
        coverage_rows.append({
            "source": source, "total": len(block), "eligible_text": block.feedback_text.count(),
            "eligible": len(candidate), "unique_pairs": len(pairs),
            "submitted": sum(statuses.get(status, 0) for status in submitted),
            "labeled": statuses.get("validated", 0), "abstained": statuses.get("abstained", 0),
            "failed": statuses.get("failed", 0), "held": statuses.get("held", 0),
            "queued": statuses.get("queued", 0), "unclassified": statuses.get("unclassified", 0),
            "labeled_pairs": pair_statuses.get("validated", 0), "abstained_pairs": pair_statuses.get("abstained", 0),
            "failed_pairs": pair_statuses.get("failed", 0), "reviewed": pairs.classification_id.isin(reviewed_ids).sum(),
        })
    comparisons, monthly_coverage = compare_feedback(eligible)
    paired = labeled.loc[labeled.score.notna()]
    alignment = tabulate(paired, ["source", "score_type", "score", "sentiment", "ai_score_signal"])
    alignment["paired_events"] = alignment.groupby(["source", "score_type"]).events.transform("sum")
    alignment["pct_of_paired"] = (100 * alignment.events / alignment.paired_events).round(2)
    return {
        "ai_coverage": pd.DataFrame(coverage_rows),
        "ai_reviewed_distributions": tabulate(labeled.loc[labeled.classification_id.isin(reviewed_ids)],
                                             ["source", "sentiment", "theme", "business_impact", "severity"]),
        "ai_comparisons": comparisons,
        "ai_theme_trends": theme_trends(comparisons, monthly_coverage),
        "ai_theme_satisfaction": theme_satisfaction(labeled),
        "ai_new_issue_candidates": potential_new_issues(labeled),
        "ai_score_alignment": alignment,
    }


ACTION_TEMPLATES = {
    "checkout_pos": ("Product", "Reproduce the reported checkout workflow problems",
                     "A checkout workflow problem", "POS response times and transaction error traces"),
    "payments": ("Product and Operations", "Review payment failures and affected workflows",
                 "Payment processing disruption", "Processor codes, payout status and payment incident logs"),
    "hardware": ("Product", "Reproduce the reported device issues",
                 "A device or firmware problem", "Device logs, hardware models and reproduction steps"),
    "inventory": ("Product", "Reproduce the reported inventory discrepancies",
                  "An inventory workflow or data discrepancy", "Inventory adjustments and stock history"),
    "reporting": ("Product", "Reconcile reported discrepancies against source transactions",
                  "Export or transaction reconciliation issue", "Source transactions and reconciliation output"),
    "account_billing": ("Operations", "Review the account and billing support cases",
                        "Friction in account or billing processes", "Case histories and billing workflows"),
    "support": ("Operations", "Review support routing and recurring contact barriers",
                "Gaps in response or routing", "Case history, routing and response time logs"),
    "ecommerce": ("Product and Operations", "Reproduce the reported eCommerce workflow issues",
                  "A channel-specific workflow problem", "Channel event logs and affected workflow traces"),
    "device_pairing": ("Product", "Replay pairing and recovery on affected device models",
                       "Pairing or connection instability", "Device, firmware and pairing outcomes"),
    "payout": ("Operations", "Review examples against payout timelines",
               "A payout workflow or status issue", "Payout event history and processor records"),
    "payment_failure": ("Product and Operations", "Reproduce the reported failed payments",
                        "A payment processing failure", "Authorization codes and processor incident records"),
    "stock_sync": ("Product", "Trace stock updates between locations", "Stock quantity propagation lag",
                   "Location stock journals and synchronization timestamps"),
    "variant_sync": ("Product", "Replay changes to affected product variants", "Variant mapping or update lag",
                     "Variant change logs and warehouse-to-POS update traces"),
    "catalog_sync": ("Product", "Trace affected catalog updates across channels", "Catalog propagation delay",
                      "Product change history and catalog sync job logs"),
    "order_sync": ("Product and Operations", "Trace affected orders between systems", "Order delivery or ingestion delay",
                    "Order IDs, event delivery traces and import logs"),
    "migration": ("Product and Operations", "Review the reported migration workflow by batch",
                    "Migration-specific data or workflow friction", "Batch manifests, rollout exposure and reconciliation logs"),
    "onboarding": ("Operations", "Review the implicated onboarding step",
                     "Friction at a setup or training step", "Onboarding milestones, setup logs and case notes"),
}
SPECIFIC_ISSUES = {"stock_sync", "variant_sync", "catalog_sync", "order_sync", "migration", "onboarding",
                   "device_pairing", "payout", "payment_failure"}
DEFAULT_ACTION = ("Operations", "Review the sampled cases and identify a reproducible workflow",
                  "Common workflow issue across reported cases", "Case histories and reproducible steps")
ACTION_COLUMNS = [
    "rank", "finding_id", "source", "theme", "issue", "adverse_events", "distinct_adverse_pairs",
    "blocked_events", "labeled_events", "eligible_events", "selection_basis", "driver", "owner",
    "proposed_action", "hypothesis_to_test", "evidence_needed", "evidence_type", "source_breakdown",
    "evidence", "evidence_source", "source_record_id", "classification_id", "supporting_event_refs",
]


def event_references(events):
    return json.dumps(events[KEY + ["classification_id"]].sort_values(KEY).to_dict("records"))


def reported_problems(events):
    return events.loc[events.ai_status.eq("validated") & events.evidence_type.eq("reported_experience")
                      & events.actionability.isin(["investigable", "specific_needs_context"])]


def primary_issues(events):
    tags = events.issue_tags.map(json.loads)
    specific = tags.map(lambda values: values[0] if values and values[0] in SPECIFIC_ISSUES else None)
    return specific.fillna(events.theme)


def merchant_recurrence(events, merchant_mode):
    """Expose distinct repeated descriptions by observed merchant only in the audit export."""
    from ai_enrichment import redact

    if merchant_mode == "five_digit_candidate":
        events = group_five_digit_cores(events)
    problems = reported_problems(events)
    problems = problems.assign(issue=primary_issues(problems)).dropna(subset=["proposed_standardized_merchant_id"])
    visible = events.loc[events.classification_id.notna()]
    eligible = visible.groupby("proposed_standardized_merchant_id").size()
    labeled = visible.loc[visible.ai_status.eq("validated")].groupby("proposed_standardized_merchant_id").size()
    rows = []
    for (merchant, issue), group in problems.groupby(["proposed_standardized_merchant_id", "issue"]):
        if len(group) >= 2 and issue not in {"unclear", "other"}:
            count = group.classification_id.nunique()
            wording_count = group.feedback_text.map(redact).nunique()
            rows.append({"merchant_key": merchant, "linkage_rule": merchant_mode, "issue": issue,
                         "reported_events": len(group), "distinct_inputs": count, "distinct_clean_texts": wording_count,
                         "sources": ", ".join(sorted(group.source.unique())), "eligible_events": eligible[merchant],
                         "labeled_events": labeled[merchant], "same_wording_only": wording_count == 1,
                         "supporting_event_refs": event_references(group)})
    return pd.DataFrame(rows, columns=["merchant_key", "linkage_rule", "issue", "reported_events",
                                       "distinct_inputs", "distinct_clean_texts", "sources", "eligible_events",
                                       "labeled_events", "same_wording_only", "supporting_event_refs"])


def stakeholder_packet(events, metrics):
    """Build bounded evidence references and deterministic summary metrics."""
    from ai_enrichment import redact

    problems = reported_problems(events)
    adverse = problems.loc[problems.uncertainty.eq("low") &
                           problems.business_impact.isin(["blocked_operations", "degraded_operations", "inconvenience"])]
    adverse = adverse.assign(issue=primary_issues(adverse))
    coverage = metrics["ai_coverage"].set_index("source")
    findings, evidence_groups = [], {}
    for issue, block in adverse.groupby("issue"):
        distinct = block.classification_id.nunique()
        if (len(block) < 5 or distinct < 2 or block.feedback_text.map(redact).nunique() < 2
                or issue in {"unclear", "other"}):
            continue
        breakdown = []
        for src, channel in block.groupby("source"):
            breakdown.append({"source": src, "adverse_events": len(channel),
                              "distinct_inputs": channel.classification_id.nunique(),
                              "labeled_events": int(coverage.at[src, "labeled"]),
                              "eligible_events": int(coverage.at[src, "eligible"])})
        source = breakdown[0]["source"] if len(breakdown) == 1 else "combined"
        finding_id = f"{source}:{issue}"
        theme = str(block.theme.mode().iloc[0])
        findings.append({"finding_id": finding_id, "source": source, "theme": theme, "issue": issue,
                         "adverse_events": len(block), "distinct_adverse_pairs": distinct,
                         "blocked_events": int(block.business_impact.eq("blocked_operations").sum()),
                         "labeled_events": sum(row["labeled_events"] for row in breakdown),
                         "eligible_events": sum(row["eligible_events"] for row in breakdown),
                         "source_breakdown": breakdown})
        evidence_groups[finding_id] = block.sort_values(["business_impact", *KEY])
    findings.sort(key=lambda row: (-row["blocked_events"], -row["distinct_adverse_pairs"], row["finding_id"]))
    scored = events.loc[events.date_status.eq("valid"), "standardized_score_0_100"].dropna()
    context = []
    if not scored.empty:
        context.append({"metric_id": "pooled_satisfaction", "mean_0_100": round(float(scored.mean()), 2),
                        "scored_responses": len(scored)})
    cohort = metrics["ecommerce_sync_by_cohort"]
    cohort = cohort.loc[cohort.onboarding_cohort.eq("legacy_mig_2026_09B")]
    if not cohort.empty:
        row = cohort.iloc[0]
        context.append({"metric_id": "deterministic_cohort_sync_wording", "cohort": row.onboarding_cohort,
                        "matching_tickets": int(row.sync_complaint_tickets), "support_tickets": int(row.support_tickets)})
    return {"observed_window": [START, END], "verified_metrics": context, "findings": findings[:12]}, evidence_groups


def stakeholder_actions(packet, evidence_groups, picks):
    selection = picks
    if selection is None:
        selection = [{"finding_id": finding["finding_id"], "driver": "recurring_reports"}
                     for finding in packet["findings"][:3]]
    available = {row["finding_id"]: row for row in packet["findings"]}
    rows = []
    for rank, pick in enumerate(selection, 1):
        finding = available[pick["finding_id"]]
        evidence_group = evidence_groups[pick["finding_id"]]
        example = evidence_group.iloc[0]
        owner, action, hypothesis, check = ACTION_TEMPLATES.get(finding["issue"], DEFAULT_ACTION)
        rows.append({**finding, "rank": rank, "selection_basis": "llm_ranked" if picks else "python_screen",
                     "driver": pick["driver"], "owner": owner, "proposed_action": action,
                     "hypothesis_to_test": hypothesis, "evidence_needed": check,
                     "source_breakdown": json.dumps(finding["source_breakdown"]), "evidence_type": example.evidence_type,
                     "evidence": example.evidence, "evidence_source": example.source,
                     "source_record_id": example.source_record_id, "classification_id": example.classification_id,
                     "supporting_event_refs": event_references(evidence_group)})
    return pd.DataFrame(rows, columns=ACTION_COLUMNS)


def build_metrics(all_events, active, main, separate, profiles, raw_profile):
    valid = active[active.date_status.eq("valid")].assign(month=lambda d: d.feedback_date.str[:7])
    date_compare = [event[event.date_status.eq("valid")] for event in (main, separate)]
    decisions = tabulate(all_events, ["source", "merchant_id_format", "merchant_match_status"])
    formats = all_events.groupby(["source", "merchant_id_format"], dropna=False).agg(
        events=("source", "size"), distinct_raw_ids=("original_merchant_id", "nunique"),
        distinct_clean_tokens=("normalized_merchant_token", "nunique")).reset_index()
    text_counts = []
    for term, pattern in SIGNALS.items():
        hits = valid.feedback_text.str.contains(pattern, case=False, na=False)
        for (source, month), block in valid.groupby(["source", "month"]):
            text_counts.append({"topic_mention": term, "source": source, "month": month,
                                "mentions": int(hits.loc[block.index].sum()),
                                "text_n": int(block.feedback_text.notna().sum())})
    segments = valid[valid.source.eq("support")].assign(
        elevated=lambda d: d.ticket_priority.isin(["urgent", "high"]))
    segment_rows = []
    for field in ["plan_tier", "register_count", "onboarding_cohort", "submission_source", "platform", "app_version"]:
        for value, block in segments.groupby(field):
            segment_rows.append({"dimension": field, "value": value, "tickets": len(block),
                                 "high_or_urgent": int(block.elevated.sum()),
                                 "observed_groups": int(block.proposed_standardized_merchant_id.nunique())})
    five_digit = group_five_digit_cores(all_events)
    date_compare.append(five_digit[five_digit.date_status.eq("valid")])
    merchant_comparison = pd.DataFrame([
        merchant_counts(d, mode) for d, mode in zip(date_compare, ("enabled", "disabled", "five_digit"))
    ])
    if active.merchant_match_status.eq("official").any():
        merchant_comparison.loc[len(merchant_comparison)] = merchant_counts(valid, "official")
    candidates = main[main.merchant_match_status.eq("provisional_ls_pos")]
    candidate_summary = pd.DataFrame([{
        "overlapping_ls_pos_cores": candidates.merchant_numeric_core.nunique(),
        "candidate_events": len(candidates),
        "candidate_review_events": candidates.source.eq("review").sum(),
        "candidate_support_events": candidates.source.eq("support").sum(),
        "candidate_survey_events": candidates.source.eq("survey").sum(),
    }])
    within_reviews = candidates[candidates.source.eq("review")]
    locale_context = overlap_field(within_reviews, "reviewer_locale")
    priority_mix = tabulate(segments, ["onboarding_cohort", "submission_source", "ticket_priority"])
    source_category_mix = tabulate(segments, ["submission_source", "ticket_category", "ticket_priority"])
    review_month_platform = group_scores(valid, "rating", ["month", "platform"])
    spikes = investigate_spikes(valid)
    sync_tickets = segments[
        segments.ticket_category.eq("eCommerce & Omnichannel")
        & segments.feedback_text.str.contains(r"\b(?:sync\w*|synchron\w*)\b", case=False, na=False)
        & ~segments.feedback_text.str.match(AUTO_REPLY, case=False, na=False)
    ]
    variant_tickets = segments[
        segments.ticket_category.eq("eCommerce & Omnichannel")
        & segments.feedback_text.str.contains(r"\b(?:matrix|variants?|multi-attribute)\b", case=False, na=False)
    ]
    sync_by_cohort = segments.groupby("onboarding_cohort", dropna=False).size().rename("support_tickets").to_frame()
    sync_by_cohort["sync_complaint_tickets"] = sync_tickets.groupby("onboarding_cohort", dropna=False).size()
    sync_by_cohort["observed_affected_merchants"] = sync_tickets.groupby("onboarding_cohort", dropna=False).normalized_merchant_token.nunique()
    sync_by_cohort["sync_tickets_excluding_marked_duplicates"] = sync_tickets[
        ~sync_tickets.support_marked_duplicate.eq(True)
    ].groupby("onboarding_cohort", dropna=False).size()
    sync_by_cohort["variant_sync_tickets"] = variant_tickets.groupby("onboarding_cohort", dropna=False).size()
    sync_by_cohort["variant_sync_observed_merchant_ids"] = variant_tickets.groupby(
        "onboarding_cohort", dropna=False).normalized_merchant_token.nunique()
    count_fields = ["variant_sync_tickets", "variant_sync_observed_merchant_ids", "sync_complaint_tickets", "observed_affected_merchants", "sync_tickets_excluding_marked_duplicates"]
    sync_by_cohort[count_fields] = sync_by_cohort[count_fields].fillna(0).astype(int)
    sync_by_cohort["sync_share_of_cohort_support_pct"] = (
        100 * sync_by_cohort.sync_complaint_tickets / sync_by_cohort.support_tickets
    ).round(2)
    sync_by_cohort["share_of_all_sync_complaints_pct"] = (
        100 * sync_by_cohort.sync_complaint_tickets / len(sync_tickets)
    ).round(2) if len(sync_tickets) else 0.0
    metrics = {
        "ecommerce_sync_by_cohort": sync_by_cohort.reset_index(),
        "ai_input_screening": tabulate(valid, ["source", "ai_exclusion_reason"]),
        "quality": pd.DataFrame(profiles), "raw_profile": pd.DataFrame(raw_profile),
        "merchant_formats": formats, "merchant_status": decisions,
        "merchant_overlap": overlap_report(all_events), "merchant_context": overlap_context(all_events),
        "merchant_comparison": merchant_comparison, "merchant_candidates": candidate_summary,
        "review_locale_context": pd.DataFrame([locale_context]),
        "review_month_platform": review_month_platform,
        "review_month_version": group_scores(valid, "rating", ["month", "platform", "app_version"]),
        "priority_cohort_source": priority_mix, "priority_category_source": source_category_mix,
        "categories_month": tabulate(segments, ["month", "ticket_category"]),
        "ticket_category_spike": tabulate(segments[segments.feedback_date.eq(
            spikes.set_index("source").at["support", "peak_date"])], ["ticket_category"]),
        "review_channel_versions": tabulate(valid.dropna(subset=["platform", "app_version"]),
                                            ["source", "platform", "app_version"]),
        "monthly": tabulate(valid, ["source", "month"]), "daily": tabulate(valid, ["source", "feedback_date"]),
        "spikes": spikes, "score_summary": score_summary(valid),
        "score_distributions": tabulate(valid.dropna(subset=["score"]), ["score_type", "score"]),
        "review_by_month": group_scores(valid, "rating", ["month"]),
        "review_by_platform": group_scores(valid, "rating", ["platform"]),
        "review_by_version": group_scores(valid, "rating", ["platform", "app_version"]),
        "survey_product_csat": group_scores(valid, "csat", ["product_area"]),
        "ticket_categories": tabulate(segments, ["ticket_category"]),
        "ticket_category_priority": tabulate(segments, ["ticket_category", "ticket_priority"]),
        "ticket_segments": pd.DataFrame(segment_rows), "text_mentions": pd.DataFrame(text_counts),
        "language_context": tabulate(valid, ["source", "text_language_hint", "reviewer_locale"]),
    }
    return metrics


def run(directory, provisional=True, official_path=None, ai_directory=None, prepare=False,
        send=False, model=None, limit=24, ai_options=None, review_path=None, synthesis_mode=None):
    from ai_enrichment import enrich, review_sample, synthesize

    normalized, original_comments, profiles, raw_profile = [], [], [], []
    for source, (frame, path) in ingest(directory).items():
        events, exact = normalize(source, frame, path)
        normalized.append(events)
        text_column = next(field for field, canonical in SOURCES[source][2].items() if canonical == "feedback_text")
        original_comments.append(frame.loc[events.index, text_column].astype("string"))
        counts = events.feedback_text.value_counts()
        profiles.append({"source": source, "file": path.name, "sha256": sha256(path), "raw": len(frame),
                         "retained": len(events), "exact_duplicates_removed": exact,
                         "exact_source_id_timestamp_pairs_repeated": int(
                             frame.duplicated([
                                 column for column, canonical in SOURCES[source][2].items()
                                 if canonical in KEY or canonical == "original_date"
                             ]).sum()
                         ),
                         "missing_id": int(blank_to_na(events.original_merchant_id).isna().sum()),
                         "blank_text": int(events.feedback_text.isna().sum()),
                         "distinct_nonblank_text": len(counts),
                         "repeat_text_events_beyond_first": int(events.feedback_text.count() - len(counts)),
                         "top_text_repeats": int(counts.max()) if len(counts) else 0,
                         "invalid_dates": int(events.date_status.eq("invalid_or_missing").sum()),
                         "outside_dates": int(events.date_status.eq("outside_window").sum()),
                         "min_date": events.feedback_date.min(), "max_date": events.feedback_date.max(),
                         "invalid_scores": int(events.get("score_status", pd.Series(dtype="string")).eq("invalid").sum()),
                         "marked_merged": int(events.get("support_duplicate_status", pd.Series(dtype="string")).eq("flagged_duplicate").sum()),
                         "missed_duplicates": int(events.get("support_duplicate_status", pd.Series(dtype="string")).eq("missed_duplicate").sum()),
                         "automated_closure": int(events.get("support_automated_closure", pd.Series(dtype=bool)).sum()),
                         "predefined_auto_reply": int(
                             events.feedback_text.str.match(AUTO_REPLY, case=False, na=False).sum()
                         ) if source == "support" else 0})
        for column in frame.columns:
            values = blank_to_na(frame[column])
            raw_profile.append({"source": source, "field": column, "rows": len(frame),
                                "missing": int(values.isna().sum()), "distinct_nonblank": int(values.nunique())})
    events = pd.concat(normalized, ignore_index=True)
    assert not events.duplicated(KEY).any()
    assert len(events) + sum(row["exact_duplicates_removed"] for row in profiles) == sum(row["raw"] for row in profiles)
    events["ai_exclusion_reason"] = analytical_exclusion_reason(events)
    main, separate = match_merchants(events), match_merchants(events, provisional=False)
    pd.testing.assert_frame_equal(main[KEY + ["feedback_date"]], separate[KEY + ["feedback_date"]])
    active = main if provisional else separate
    if official_path:
        crosswalk = read_csv(official_path)
        needed = ["source", "original_merchant_id", "official_merchant_id"]
        if (not set(needed).issubset(crosswalk) or crosswalk[needed].eq("").any().any()
                or crosswalk.duplicated(needed[:2]).any()):
            raise ValueError("Crosswalk needs unique source + original_merchant_id and nonempty official_merchant_id")
        active = match_merchants(events, crosswalk=crosswalk)
    options = ai_options or {}
    original_feedback = pd.concat(original_comments, ignore_index=True)
    enriched = enrich(active, ai_directory, prepare, send, model, limit,
                      original_feedback=original_feedback, **options)
    label_model = enriched.attrs.pop("ai_model", None)
    usage = enriched.attrs.pop("ai_usage")
    enriched["ai_score_signal"] = score_comment_signal(enriched)
    pd.testing.assert_frame_equal(active[KEY], enriched[KEY])
    review, quality, submitted = review_sample(enriched, review_path)
    metrics = build_metrics(active, enriched, main, separate, profiles, raw_profile)
    metrics.update(hybrid_metrics(enriched.loc[enriched.date_status.eq("valid")].assign(
        month=lambda table: table.feedback_date.str[:7]), submitted.classification_id))
    linkage = "official_crosswalk" if official_path else ("five_digit_candidate" if provisional else "separate_id_formats")
    metrics["ai_merchant_recurrence"] = merchant_recurrence(enriched, linkage)
    packet, examples = stakeholder_packet(enriched, metrics)
    picks, synthesis_usage = synthesize(ai_directory, packet, model or label_model, mode=synthesis_mode,
                                        rates=options.get("rates"))
    metrics["ai_stakeholder_actions"] = stakeholder_actions(packet, examples, picks)
    usage_tables = [table for table in (usage, synthesis_usage) if not table.empty]
    metrics["ai_usage"] = pd.concat(usage_tables, ignore_index=True) if usage_tables else usage
    metrics["ai_review_quality"] = quality
    enriched.attrs["ai_review_sample"] = review
    return active, enriched, metrics


def export(out, unified, enriched, metrics, local=False):
    out.mkdir(parents=True, exist_ok=True)
    drop = ["feedback_text", "ticket_resolution", "source_record_id", "original_merchant_id",
            "normalized_merchant_token", "merchant_numeric_core", "proposed_standardized_merchant_id",
            "original_date", "original_time_utc", "evidence", "classification_id", "subthemes"]
    for name, data in (("unified_feedback", unified), ("enriched_feedback", enriched)):
        if not local:
            data = data.drop(columns=drop, errors="ignore")
            data.insert(0, "release_event_key", [f"event-{n:05}" for n in range(1, len(data) + 1)])
        path = out / f"{name}.csv"
        data.to_csv(path, index=False)
        copy = pd.read_csv(path, dtype="string")
        key = KEY if local else ["release_event_key"]
        if len(copy) != len(data) or copy[key].duplicated().any() or copy[key].isna().any().any():
            raise ValueError(f"Export failed reconciliation: {name}")
    for name, table in metrics.items():
        if not local:
            if name in {"ai_merchant_recurrence", "ai_new_issue_candidates"}:
                continue
            if name == "ai_stakeholder_actions":
                table = table.drop(columns=["evidence", "evidence_source", "source_record_id",
                                            "classification_id", "supporting_event_refs"])
            if name == "ai_comparisons":
                table = table.loc[~table.measure.str.endswith("subtheme")].reset_index(drop=True)
        path = out / f"{name}.csv"
        table.to_csv(path, index=False)
        pd.testing.assert_frame_equal(pd.read_csv(path, keep_default_na=False, dtype=str),
                                      table.astype("string").fillna("").astype(str), check_dtype=False)
    if local:
        review = group_five_digit_cores(unified)[REVIEW_COLUMNS].copy()
        review["standardized_score_0_100"] = review.standardized_score_0_100.astype("string").str.replace(
            r"\.0$", "", regex=True
        )
        review.to_csv(out / "cleaned_merge_feedback.csv", index=False, encoding="utf-8-sig", lineterminator="\r\n")
        export_analytical_data(review, out / "analytical_data.csv")
        from ai_enrichment import COLUMNS

        columns = KEY + ["ai_status", "ai_score_signal", *COLUMNS]
        enriched.loc[enriched.ai_status.isin(["validated", "abstained"]), columns].to_csv(
            out / "ai_classifications.csv", index=False)
        enriched.attrs["ai_review_sample"].to_csv(out / "ai_review_sample.csv", index=False)


def eda_profile(source, frame, mapping):
    """Profile fields without exposing identifiers, free text, or exact timestamps."""
    rows, distributions = [], []
    for field in frame:
        name = mapping.get(field, field)
        values = blank_to_na(frame[field])
        present = values.dropna()
        invalid = pd.Series(False, index=present.index)
        kind = "categorical"
        profile_values = present
        if name == "original_merchant_id":
            kind = "merchant ID"
            token = present.str.upper()
            profile_values = pd.Series("unrecognized", index=present.index, dtype="string")
            for label, pattern in FORMATS.items():
                profile_values.loc[token.str.fullmatch(pattern)] = label
            invalid = profile_values.eq("unrecognized")
        elif name == "source_record_id":
            kind = "event ID"
            profile_values = present.str.replace(r"\d", "D", regex=True)
        elif name in {"feedback_text", "ticket_resolution"}:
            kind = "free text"
            profile_values = pd.cut(present.str.len(), bins=[0, 40, 100, 200, 400, float("inf")],
                                    labels=["1–40 chars", "41–100 chars", "101–200 chars",
                                            "201–400 chars", "401+ chars"]).astype("string")
        elif name in {"original_date", "feedback_date", "original_time_utc"}:
            kind = "date/time"
            profile_values = present.str.replace(r"\d", "D", regex=True)
            if name == "original_time_utc":
                invalid = pd.to_datetime(present, format="%H:%M:%S", errors="coerce").isna()
            else:
                invalid = pd.to_datetime(present, format="mixed", utc=True, errors="coerce").isna()
        elif name in {"original_score", "standardized_score_0_100", "register_count"}:
            kind = "numeric"
            number = pd.to_numeric(present, errors="coerce")
            invalid = number.isna() | number.mod(1).ne(0).fillna(True)
            if name == "register_count":
                invalid |= number.lt(0).fillna(False)
            elif name == "standardized_score_0_100":
                invalid |= ~number.between(0, 100).fillna(False)
            elif source == "review":
                invalid |= ~number.between(1, 5).fillna(False)
            else:
                types = blank_to_na(frame["survey_type" if "survey_type" in frame else "score_type"]).str.lower()
                invalid |= ~(
                    (types.eq("nps") & number.between(0, 10))
                    | (types.eq("csat") & number.between(1, 5))
                ).reindex(present.index).fillna(False)
        elif name == "ticket_priority":
            invalid = ~present.str.lower().isin(["low", "normal", "high", "urgent"])
        elif name in {"score_type", "survey_type"}:
            allowed = ["rating"] if source == "review" else ["nps", "csat"]
            invalid = ~present.str.lower().isin(allowed)
        rows.append({
            "source": source, "field": field, "dtype": str(frame[field].dtype), "content": kind,
            "rows": len(values), "present": len(present), "missing": int(values.isna().sum()),
            "missing_pct": round(100 * values.isna().mean(), 2) if len(values) else None,
            "completeness_pct": round(100 * values.notna().mean(), 2) if len(values) else None,
            "distinct": int(present.nunique()), "invalid_or_unexpected": int(invalid.sum()),
        })
        for value, n in profile_values.value_counts().items():
            distributions.append({"source": source, "field": field, "value_or_pattern": str(value),
                                  "events": int(n), "pct_of_present": round(100 * n / len(present), 2)})
    return rows, distributions


def eda_distribution(events, field):
    """Use the supplied table as the denominator and show the uncovered bucket."""
    values = blank_to_na(events[field]).fillna("(missing or unavailable)")
    counts = values.value_counts()
    return pd.DataFrame({"value": counts.index, "events": counts.values,
                         "denominator": len(events), "pct": (100 * counts.values / len(events)).round(2)})


def eda_satisfaction(scored, field=None):
    """Describe standardized scores and the contributing instruments in each segment."""
    rows = []
    segments = [("All scored events", scored)] if field is None else scored.groupby(field, dropna=False)
    for name, segment in segments:
        values = segment.standardized_score_0_100.astype(float)
        n = len(values)
        low = int(values.le(25).sum())
        high = int(values.ge(75).sum())
        counts = segment.score_type.value_counts()
        rows.append({
            "segment": "(unknown)" if pd.isna(name) else str(name),
            "n": n, "mean": values.mean(), "median": values.median(),
            "low_pct": 100 * low / n if n else None, "high_pct": 100 * high / n if n else None,
            "low_n": low, "high_n": high,
            "nps_responses": counts.get("nps", 0), "csat_responses": counts.get("csat", 0),
            "app_ratings": counts.get("rating", 0),
            "sd": values.std(), "min": values.min(), "max": values.max(),
            "q1": values.quantile(.25), "q3": values.quantile(.75),
        })
    return pd.DataFrame(rows).round(2)


def eda_scores_by_instrument(scored, field, standardized):
    """Compare the already computed pooled row with separate native-score rows."""
    summary_columns = ["segment", "measure", "n", "mean", "median"]
    pooled = standardized.assign(measure="standardized").reindex(columns=summary_columns)
    native = (
        scored.assign(segment=scored[field].astype("string").fillna("(unknown)"), measure=scored.score_type)
        .groupby(["segment", "measure"], observed=True).score
        .agg(n="count", mean="mean", median="median")
        .reset_index()
        .round(2)
    )
    # Put the pooled row first, followed by the native instruments in each segment.
    return (
        pd.concat([pooled, native], ignore_index=True)
        .sort_values("segment", kind="stable", ignore_index=True)[summary_columns]
    )


def eda_relationships(events, scored):
    from scipy import stats

    support = events[events.source.eq("support") & events.normalized_merchant_token.notna()].copy()
    support["elevated"] = support.ticket_priority.isin(["high", "urgent"])
    merchants = support.groupby("normalized_merchant_token").agg(
        median_registers=("register_count", "median"), ticket_events=("source", "size"),
        high_priority_pct=("elevated", "mean"),
    ).dropna()
    merchants["high_priority_pct"] *= 100
    merchants = merchants.astype(float)

    findings = []
    valid_pair = len(merchants) >= 10 and merchants[["median_registers", "ticket_events"]].nunique().min() > 1
    if valid_pair:
        result = stats.spearmanr(merchants.median_registers, merchants.ticket_events)
        findings.append({"comparison": "Registers and ticket volume", "method": "Spearman rank correlation",
                         "n": len(merchants), "statistic": float(result.statistic), "p_value": float(result.pvalue),
                         "basis": "One row per observed support ID token. Ticket counts measure intake."})

    csat = scored[scored.score_type.eq("csat") & scored.normalized_merchant_token.notna()].copy()
    for dimension in ("respondent_role", "product_area"):
        eligible = csat.dropna(subset=[dimension])
        single = eligible.groupby("normalized_merchant_token")[dimension].transform("nunique").eq(1)
        by_merchant = eligible[single].groupby([dimension, "normalized_merchant_token"]).score.median()
        named_groups = {name: group.to_numpy(dtype=float) for name, group in by_merchant.groupby(level=0)
                        if len(group) >= 10}
        groups = list(named_groups.values())
        if len(groups) >= 2 and len(set(value for group in groups for value in group)) > 1:
            result = stats.kruskal(*groups)
            findings.append({"comparison": f"CSAT by {dimension}", "method": "Kruskal–Wallis, exploratory",
                             "n": sum(map(len, groups)), "statistic": float(result.statistic),
                             "p_value": float(result.pvalue),
                             "basis": "Group sizes " + ", ".join(f"{name} ({len(group)})"
                                                                for name, group in named_groups.items())
                                      + ". One median per token appearing in a single group."})
        else:
            findings.append({"comparison": f"CSAT by {dimension}", "method": "Descriptive only",
                             "n": len(by_merchant), "statistic": None, "p_value": None,
                             "basis": "Insufficient group size or score variation for comparison."})
    tests = pd.DataFrame(findings)
    tested = tests.p_value.notna()
    tests["adjusted_p"] = (tests.p_value * tested.sum()).clip(upper=1)
    tests["interpretation"] = "Descriptive only"
    tests.loc[tested, "interpretation"] = "Insufficient evidence at adjusted 0.05"
    tests.loc[tests.adjusted_p.lt(.05), "interpretation"] = "Exploratory association at adjusted 0.05"
    ranks = merchants.corr(method="spearman")
    score_summary = merchants.describe().rename_axis("statistic").reset_index().round(3)
    for field in ("p_value", "adjusted_p"):
        tests[field] = tests[field].map(lambda value: float(f"{value:.5g}") if pd.notna(value) else None)
    return tests, ranks.rename_axis("variable").reset_index().round(3), score_summary, merchants


def build_eda(directory, unified, metrics):
    """Assemble deterministic tables and chart data for the full EDA report."""
    raw_profile, raw_values, cleaned_profile, cleaned_values, reconciliation = [], [], [], [], []
    derived = ["feedback_date", "date_status", "text_language_hint", "merchant_id_format",
               "merchant_numeric_core", "merchant_match_status"]
    scored_fields = ["score_type", "score_status", "standardized_score_0_100"]
    support_fields = ["original_time_utc", "support_marked_duplicate", "support_duplicate_status",
                      "support_automated_closure"]
    for source, (raw, _) in ingest(directory).items():
        mapping = SOURCES[source][2]
        cleaned = unified[unified.source.eq(source)]
        fields = list(mapping.values()) + derived + (support_fields if source == "support" else scored_fields)
        p, v = eda_profile(source, raw, mapping)
        raw_profile.extend(p)
        raw_values.extend(v)
        p, v = eda_profile(source, cleaned[fields], {})
        cleaned_profile.extend(p)
        cleaned_values.extend(v)
        id_before = int(blank_to_na(raw.merchant_id).isna().sum())
        id_after = int(blank_to_na(cleaned.original_merchant_id).isna().sum())
        reconciliation.append({"source": source, "raw": len(raw), "cleaned": len(cleaned),
                               "exact_duplicates_raw": int(raw.duplicated().sum()),
                               "exact_duplicates_removed": len(raw) - len(cleaned),
                               "missing_id_raw": id_before, "missing_id_cleaned": id_after,
                               "invalid_dates_cleaned": int(cleaned.date_status.eq("invalid_or_missing").sum()),
                               "invalid_scores_cleaned": int(cleaned.score_status.eq("invalid").sum())})

    valid = unified[unified.date_status.eq("valid")].copy()
    support = valid[valid.source.eq("support")]
    scored = valid[valid.standardized_score_0_100.notna()]
    filtered = valid[analytical_exclusion_reason(valid).isna()]
    populations = pd.DataFrame({
        "source": ["support", "survey", "review"],
        "raw": [r["raw"] for r in reconciliation],
        "cleaned": [r["cleaned"] for r in reconciliation],
        "analytical": [int(filtered.source.eq(r["source"]).sum()) for r in reconciliation],
    })
    # Use a complete source-date calendar so days with zero events remain visible.
    calendar = pd.date_range(START, END, name="date")
    index = pd.MultiIndex.from_product([populations.source, calendar], names=["source", "date"])
    daily = valid.assign(date=pd.to_datetime(valid.feedback_date)).groupby(["source", "date"]).size()
    daily = daily.reindex(index, fill_value=0).rename("events").reset_index()
    daily["week_start"] = daily.date - pd.to_timedelta(daily.date.dt.dayofweek, unit="D")
    weekly = daily.groupby(["source", "week_start"]).agg(events=("events", "sum"), days_in_window=("date", "size")).reset_index()
    weekly["events_per_day"] = (weekly.events / weekly.days_in_window).round(2)
    weekly["week_start"] = weekly.week_start.dt.strftime("%Y-%m-%d")
    daily["date"] = daily.date.dt.strftime("%Y-%m-%d")
    bounds = daily.groupby("source").events.quantile([.25,.75]).unstack()
    bounds.columns = ["q1", "q3"]
    bounds["lower"] = bounds.q1 - 1.5 * (bounds.q3 - bounds.q1)
    bounds["upper"] = bounds.q3 + 1.5 * (bounds.q3 - bounds.q1)
    daily = daily.join(bounds, on="source")
    daily["flag"] = pd.Series("Within fences", index=daily.index)
    daily.loc[daily.events.lt(daily.lower), "flag"] = "Unusually low"
    daily.loc[daily.events.gt(daily.upper), "flag"] = "Unusually high"

    candidate_events = group_five_digit_cores(unified)
    merchant_id = "proposed_standardized_merchant_id"
    groups = candidate_events.loc[valid.index].groupby([merchant_id, "source"]).size()
    channel_columns = ["support", "survey", "review"]
    merchant_views = (
        groups.unstack(fill_value=0)
        .reindex(columns=channel_columns, fill_value=0)
        .rename_axis(columns=None)
    )
    merchant_views.insert(0, "events", merchant_views[channel_columns].sum(axis=1))
    merchant_views = merchant_views.reset_index().sort_values(
        ["events", merchant_id], ascending=[False, True], ignore_index=True
    )
    top = merchant_views.head(10).copy()
    top.insert(0, "group_rank", range(1, len(top) + 1))
    top["share_of_grouped_events_pct"] = (100 * top.events / merchant_views.events.sum()).round(2)
    frequency = merchant_views.groupby("events").agg(
        observed_groups=(merchant_id, "size"), total_events=("events", "sum"),
        support=("support", "sum"), survey=("survey", "sum"), review=("review", "sum"),
    ).rename_axis("events_per_group").reset_index()
    frequency.insert(2, "pct_of_groups", (100 * frequency.observed_groups / len(merchant_views)).round(2))

    scale_counts = tabulate(scored, ["score_type", "score", "standardized_score_0_100"])
    scale_counts["denominator"] = scale_counts.groupby("score_type").events.transform("sum")
    scale_counts["pct"] = (100 * scale_counts.events / scale_counts.denominator).round(2)
    pooled_distribution = eda_distribution(scored, "standardized_score_0_100")
    pooled_distribution["value"] = pd.to_numeric(pooled_distribution.value)
    pooled_distribution = pooled_distribution.sort_values("value")
    fences = []
    for kind, data in scored.groupby("score_type"):
        q1, q3 = data.score.quantile([.25, .75]).tolist()
        lower, upper = float(q1 - 1.5 * (q3 - q1)), float(q3 + 1.5 * (q3 - q1))
        flagged = int((data.score.lt(lower) | data.score.gt(upper)).sum())
        fences.append(dict(score_type=kind, n=len(data), q1=q1, q3=q3, lower=lower, upper=upper,
                           outliers=flagged, outlier_pct=round(100 * flagged / len(data), 2)))

    tests, heatmap, pair_summary, pair_data = eda_relationships(valid, scored)
    detail_fields = {
        "By instrument": ("score_type", scored),
        "By product area": ("product_area", scored[scored.source.eq("survey")]),
        "By respondent role": ("respondent_role", scored[scored.source.eq("survey")]),
        "By language hint": ("text_language_hint", scored),
        "By reviewer locale": ("reviewer_locale", scored[scored.source.eq("review")]),
        "By app platform": ("platform", scored[scored.source.eq("review")]),
        "By month": ("month", scored.assign(month=scored.feedback_date.str[:7])),
    }
    satisfaction = {"Overall standardized satisfaction": eda_satisfaction(scored)}
    for label, (field, data) in detail_fields.items():
        summarized = eda_satisfaction(data, field)
        satisfaction[label] = summarized
        if label != "By instrument":
            title = f"Native and standardized scores by {label.removeprefix('By ')}"
            satisfaction[title] = eda_scores_by_instrument(data, field, summarized)
    count_views = {field: eda_distribution(valid, field) for field in ("source", "platform", "app_version", "text_language_hint")}
    count_views["reviewer_locale"] = eda_distribution(valid[valid.source.eq("review")], "reviewer_locale")
    support_views = {field: eda_distribution(support, field) for field in
                     ("ticket_category", "ticket_priority", "plan_tier", "submission_source", "onboarding_cohort", "register_count")}
    low_volume = daily.loc[daily.flag.ne("Within fences")]
    tables = {
        "overview": {"Population reconciliation": populations},
        "profiling": {"Raw field profile": pd.DataFrame(raw_profile), "Raw value distributions": pd.DataFrame(raw_values),
                      "Cleaned field profile": pd.DataFrame(cleaned_profile), "Cleaned value distributions": pd.DataFrame(cleaned_values)},
        "quality": {"Raw and cleaned reconciliation": pd.DataFrame(reconciliation),
                    "Source quality checks": metrics["quality"].drop(columns=["sha256"]),
                    "Merchant formats": metrics["merchant_status"], "Language and locale": metrics["language_context"],
                    "Analytical screening": metrics["ai_input_screening"]},
        "volume": count_views,
        "tickets": support_views,
        "scores": {"Native KPIs": metrics["score_summary"], "Score distribution on both scales": scale_counts,
                   "Pooled 0–100 frequency": pooled_distribution},
        "satisfaction": satisfaction,
        "merchants": {"Matching sensitivity": metrics["merchant_comparison"], "Top 10 groups by rank": top,
                      "Observed groups by event count": frequency, "Candidate group detail": merchant_views,
                      "Migration cohort sync complaints": metrics["ecommerce_sync_by_cohort"]},
        "trends": {"Weekly feedback": weekly, "Monthly feedback": metrics["monthly"], "Daily feedback": daily},
        "statistics": {"Exploratory tests": tests, "Support Spearman matrix": heatmap, "Pair-plot data summary": pair_summary},
        "anomalies": {"Daily volume fences": bounds.reset_index(), "Days outside daily fences": low_volume,
                      "Peak day context": metrics["spikes"], "Score fences by native scale": pd.DataFrame(fences)},
        "methods": {},
    }
    pooled = satisfaction["Overall standardized satisfaction"].iloc[0]
    batch = metrics["ecommerce_sync_by_cohort"]
    batch = batch[batch.onboarding_cohort.eq("legacy_mig_2026_09B")]
    synthesis_context = {
        "window": {"start": START, "end": END},
        "metrics": [
            {"metric_id": "overall_satisfaction", "value": float(pooled["mean"]), "denominator": int(pooled.n),
             "unit": "points on 0–100 scale", "population": "valid NPS, CSAT and app ratings",
             "method": "Equal weight per response after scaling each instrument by its endpoints"},
            {"metric_id": "analytical_population", "value": len(filtered),
             "denominator": len(unified), "unit": "events", "population": "cleaned feedback",
             "method": "Remove duplicates, automation and low-information messages"},
            {"metric_id": "pooled_low_scores", "value": int(pooled.low_n), "denominator": int(pooled.n),
             "unit": "responses", "population": "valid scored events",
             "method": "Standardized score at or below 25"},
        ],
    }
    if not batch.empty:
        row = batch.iloc[0]
        synthesis_context["metrics"].append({
            "metric_id": "sep_migration_sync_complaints", "value": int(row.sync_complaint_tickets),
            "denominator": int(row.support_tickets), "unit": "support tickets",
            "population": "legacy_mig_2026_09B", "method": "Explicit sync wording within eCommerce & Omnichannel",
        })
    return {"tables": tables, "pair_data": pair_data.reset_index(drop=True), "synthesis_context": synthesis_context,
            "window": (START, END)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--out", type=Path, default=ROOT / "outputs")
    parser.add_argument("--no-provisional-match", action="store_true")
    parser.add_argument("--official-crosswalk", type=Path)
    parser.add_argument("--local-audit", type=Path, help="Private folder for the cleaned and analytical feedback exports")
    parser.add_argument("--ai-directory", type=Path, help="Private folder for the AI review queue/cache")
    ai_action = parser.add_mutually_exclusive_group()
    ai_action.add_argument("--prepare-ai", action="store_true")
    ai_action.add_argument("--approve-ai-queue", action="store_true", help="Authorize the inspected queue for the selected model")
    ai_action.add_argument("--send-approved-ai", action="store_true")
    ai_action.add_argument("--prepare-ai-synthesis", action="store_true")
    ai_action.add_argument("--approve-ai-synthesis", action="store_true")
    ai_action.add_argument("--send-ai-synthesis", action="store_true")
    parser.add_argument("--model", help="OpenAI model explicitly selected for an authorized run")
    parser.add_argument("--pilot-size", type=int, default=24)
    parser.add_argument("--full-ai", action="store_true", help="Prepare all distinct candidate inputs with --prepare-ai")
    parser.add_argument("--ai-batch-size", type=int, default=4, help="Approved inputs per source-homogeneous request")
    parser.add_argument("--max-ai-requests", type=int, help="Cap classification API requests in this invocation")
    parser.add_argument("--retry-failed-ai", action="store_true", help="Explicitly retry failed and interrupted cached inputs")
    parser.add_argument("--ai-rates", type=float, nargs=2, metavar=("INPUT_USD_PER_M", "OUTPUT_USD_PER_M"),
                        help="Current model prices supplied by the operator for token cost estimates")
    parser.add_argument("--ai-review-results", type=Path, help="Completed private AI review sample CSV")
    parser.add_argument("--eda", action="store_true", help="Create the full offline EDA HTML report")
    parser.add_argument("--eda-json", action="store_true", help="Also persist one structured EDA JSON")
    args = parser.parse_args()
    synthesis_mode = next((mode for mode, flag in (
        ("prepare", args.prepare_ai_synthesis), ("approve", args.approve_ai_synthesis), ("send", args.send_ai_synthesis),
    ) if flag), None)
    if (args.prepare_ai or args.send_approved_ai or args.approve_ai_queue or synthesis_mode or args.ai_review_results) and not args.ai_directory:
        parser.error("AI review actions require --ai-directory")
    if (args.approve_ai_queue or args.send_approved_ai or synthesis_mode) and not args.model:
        parser.error("Approving or sending inputs, and preparing synthesis, require --model")
    if args.full_ai and not args.prepare_ai:
        parser.error("--full-ai is used with --prepare-ai")
    if not 1 <= args.ai_batch_size <= 8 or (args.max_ai_requests is not None and args.max_ai_requests < 1):
        parser.error("Use an AI batch size between 1 and 8 and a positive request limit")
    if args.ai_rates and not all(math.isfinite(rate) and rate >= 0 for rate in args.ai_rates):
        parser.error("Token cost rates must be nonnegative finite prices per million tokens")
    if args.pilot_size < 1:
        parser.error("--pilot-size must be positive")
    if args.local_audit and args.local_audit.resolve() == args.out.resolve():
        parser.error("Private --local-audit and --out must be different directories")
    if args.local_audit and args.ai_review_results and (
        args.local_audit / "ai_review_sample.csv"
    ).resolve() == args.ai_review_results.resolve():
        parser.error("Use a separate filename for completed reviews to preserve the reviewer input")
    unified, enriched, metrics = run(args.data, not args.no_provisional_match, args.official_crosswalk,
                                     args.ai_directory, args.prepare_ai, args.send_approved_ai,
                                     args.model, None if args.full_ai else args.pilot_size, ai_options={
                                         "approve": args.approve_ai_queue, "batch_size": args.ai_batch_size,
                                         "max_requests": args.max_ai_requests, "retry_failed": args.retry_failed_ai,
                                         "rates": args.ai_rates,
                                     }, review_path=args.ai_review_results, synthesis_mode=synthesis_mode)
    export(args.out, unified, enriched, metrics)
    if args.local_audit:
        export(args.local_audit, unified, enriched, metrics, local=True)
    if args.eda or args.eda_json:
        from reports import full_eda_report

        eda = build_eda(args.data, unified, metrics)
        full_eda_report(eda, args.out / "EDA_Full_Report.html")
        if args.eda_json:
            structured = {
                "synthesis_context": eda["synthesis_context"],
                "sections": {
                    section: {name: json.loads(table.to_json(orient="records", force_ascii=False))
                              for name, table in tables.items()}
                    for section, tables in eda["tables"].items()
                },
            }
            destination = args.out / "eda" / "eda_results.json"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(structured, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(metrics["quality"][["source", "raw", "retained", "blank_text", "missing_id"]].to_string(index=False))
    print(metrics["merchant_comparison"].to_string(index=False))
    if args.ai_directory:
        print(metrics["ai_coverage"][["source", "eligible", "unique_pairs", "labeled", "abstained", "failed",
                                      "held", "queued", "unclassified"]].to_string(index=False))
        usage = metrics["ai_usage"]
        if not usage.empty:
            print(usage.loc[usage.scope.eq("this_invocation")].to_string(index=False))


if __name__ == "__main__":
    main()
