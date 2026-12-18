"""Check released output reconciliation plus matching and AI edge cases."""
import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from ai_enrichment import (
    CONTEXT_FIELDS, check_queue, eligible_groups, enrich, redact, request_labels, review_sample,
    valid_picks, validate, verified_evidence,
)
from pipeline import (
    AUTO_REPLY, REVIEW_COLUMNS, analytical_exclusion_reason, build_eda, export, group_five_digit_cores, match_merchants,
    read_csv, run, score_comment_signal, theme_trends,
)


class FakeOpenAIError(Exception):
    """Local test double for an API failure."""


def fixture_labels(payload):
    return {"request_key": payload["request_key"], "evidence": "Checkout stopped",
            "theme": "checkout_pos", "business_impact": "blocked_operations", "sentiment": "negative",
            "decision": "label", "uncertainty": "low", "subthemes": ["checkout outage"],
            "issue_tags": ["checkout_flow"], "evidence_type": "reported_experience",
            "actionability": "investigable", "emotional_cue": "none_observed",
            "emotional_intensity": "ordinary", "sarcasm": "not_indicated"}


def validate_ai_contract():
    with TemporaryDirectory() as scratch:
        queue = Path(scratch)
        fixture = pd.DataFrame([
            {"source": "support", "source_record_id": "s1", "feedback_text": "Checkout stopped. Contact one@example.com.",
             "text_language_hint": "en", "date_status": "valid", "ai_exclusion_reason": None},
            {"source": "support", "source_record_id": "s2", "feedback_text": "Checkout stopped. Contact two@example.com.",
             "text_language_hint": "en", "date_status": "valid", "ai_exclusion_reason": None},
            {"source": "support", "source_record_id": "s3", "feedback_text": "Checkout stopped. Contact two@example.com.",
             "text_language_hint": "en", "date_status": "valid", "ai_exclusion_reason": "duplicate_record"},
            {"source": "review", "source_record_id": "r1", "feedback_text": "Checkout stopped. Contact two@example.com.",
             "text_language_hint": "en", "date_status": "valid", "ai_exclusion_reason": None},
            {"source": "survey", "source_record_id": "q1", "feedback_text": "Ça.",
             "text_language_hint": "fr", "date_status": "valid", "ai_exclusion_reason": None},
            {"source": "survey", "source_record_id": "q2", "feedback_text": "Checkout stopped repeatedly.",
             "text_language_hint": "en", "date_status": "valid", "ai_exclusion_reason": None},
        ])
        staged = enrich(fixture, queue, prepare=True, limit=None)
        assert staged.ai_status.tolist() == ["held", "held", "not_eligible", "held", "held", "held"]
        items = json.loads((queue / "queue.json").read_text(encoding="utf-8"))
        assert len(items) == 4
        invalid_queue = [items[0] | {"source_record_id": "an_unrelated_event"}, *items[1:]]
        try:
            check_queue(invalid_queue, eligible_groups(fixture))
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid representative event was accepted")
        payload = items[0]["payload"]
        assert set(payload) == {"request_key", "feedback"} and "@example.com" not in payload["feedback"]
        assert redact("Merchant ID: LS-12345").endswith("[REDACTED]")
        response = fixture_labels(payload)
        assert validate(response, payload)
        assert not validate(response | {"evidence": "Invented"}, payload)
        assert not validate(response | {"issue_tags": ["invented"]}, payload)
        assert not validate(response | {"request_key": "other"}, payload)
        assert not validate(response | {"evidence_type": "verified_technical_problem"}, payload)
        assert not validate(response | {"sarcasm": "possible"}, payload)
        assert not validate(response | {"evidence": "[REDACTED]"}, payload)
        matching = pd.DataFrame({"clean": [payload["feedback"], payload["feedback"]]})
        exact_quotes = pd.Series(["	Checkout\n stopped.", "Checkout stopped!"])
        assert verified_evidence(response, matching, exact_quotes) == ["Checkout\n stopped", "Checkout stopped"]
        assert verified_evidence(response, matching, exact_quotes.replace("Checkout stopped!", "Another quote")) is None
        sent = []

        def fake_create(**kwargs):
            assert "tools" not in kwargs and kwargs["store"] is False
            assert kwargs["text"]["format"]["strict"]
            batch = json.loads(kwargs["input"])["items"]
            assert all(set(item) == {"request_key", "feedback"} for item in batch)
            sent.append(batch)
            labels = []
            for item in batch:
                if item["feedback"].startswith("Ça"):
                    labels.append(fixture_labels(item) | {"decision": "abstain", "theme": "unclear",
                                  "sentiment": "unclear", "business_impact": "insufficient_information",
                                  "uncertainty": "high", "evidence": "", "subthemes": [], "issue_tags": [],
                                  **dict.fromkeys(CONTEXT_FIELDS, "unclear")})
                elif item["feedback"] != "Checkout stopped repeatedly." or len(sent) > 3:
                    labels.append(fixture_labels(item))
            return SimpleNamespace(output_text=json.dumps({"results": labels}),
                                   usage=SimpleNamespace(input_tokens=100, output_tokens=25))

        client = SimpleNamespace(responses=SimpleNamespace(create=fake_create))
        enrich(fixture, queue, approve=True, model="synthetic")
        with patch.dict(sys.modules, {"openai": SimpleNamespace(OpenAIError=FakeOpenAIError)}), patch(
            "ai_enrichment.openai_client", return_value=client
        ):
            step = enrich(fixture, queue, send=True, model="synthetic", max_requests=1)
            assert len(sent) == 1
            assert step.ai_status.tolist()[:3] == ["validated", "validated", "not_eligible"]
            assert step.ai_status.tolist()[3:] == ["queued", "queued", "queued"]
            end = enrich(fixture, queue, send=True, model="synthetic", rates=(1, 2))
            assert len(sent) == 3 and sorted(map(len, sent)) == [1, 1, 2]
            assert end.ai_status.tolist() == ["validated", "validated", "not_eligible", "validated", "abstained", "failed"]
            assert end.attrs["ai_usage"].query("scope == 'this_invocation'").api_calls.sum() == 2
            assert end.attrs["ai_usage"].query("scope == 'queue_history'").estimated_usd.sum() == .00045
            enrich(fixture, queue, send=True, model="synthetic")
            assert len(sent) == 3
            enrich(fixture, queue, prepare=True, limit=None)
            enrich(fixture, queue, approve=True, model="synthetic")
            enrich(fixture, queue, send=True, model="synthetic")
            assert len(sent) == 3
            retry = enrich(fixture, queue, send=True, model="synthetic", retry_failed=True)
            assert len(sent) == 4 and retry.ai_status.iat[5] == "validated"
            assert len(retry) == len(fixture)

        sample, quality, _ = review_sample(end)
        assert len(sample) == 3 and set(sample.source) == {"support", "survey", "review"}
        assert quality.empty
        sample.loc[sample.source.eq("support"), ["review_sentiment", "review_evidence_ok"]] = ["negative", "yes"]
        completed = queue / "completed.csv"
        sample.to_csv(completed, index=False)
        _, quality, submitted = review_sample(end, completed)
        assert len(submitted) == 1 and quality.agreements.sum() == 2
        scored = end.assign(score_type=["nps", "csat", "rating", "rating", "nps", "csat"],
                            score=[9, 5, 4, 2, 5, 4])
        assert score_comment_signal(scored).tolist()[:4] == [
            "high_score_negative_text", "high_score_negative_text", "not_comparable", "no_strong_mismatch"]
        assert request_labels(SimpleNamespace(responses=SimpleNamespace(create=lambda **kw: SimpleNamespace(
            output_text=json.dumps({"results": [response, response]})))), [items[0]], "synthetic")[0] == {}

    packet = {"findings": [{"finding_id": "example", "blocked_events": 0}]}
    assert valid_picks({"picks": [{"finding_id": "example", "driver": "recurring_reports"}]}, packet)
    assert valid_picks({"picks": [{"finding_id": "example", "driver": "blocked_workflow"}]}, packet) is None
    assert valid_picks({"picks": [{"finding_id": "invented", "driver": "recurring_reports"}]}, packet) is None

    months = pd.DataFrame([{"source": "combined", "dimension": "month", "segment": "2026-10",
                            "measure": "issue_tag", "label": "stock_sync", "events": 3, "distinct_inputs": 2}])
    coverage = {("combined", month): {"eligible_events": 20, "labeled_events": 20, "coverage_pct": 100,
                                     "eligible_inputs": 18, "labeled_inputs": 18}
                for month in ("2026-09", "2026-10")}
    trends = theme_trends(months, coverage).set_index("month")
    assert trends.at["2026-10", "signal"] == "newly_observed"
    assert trends.at["2026-10", "change_pp"] == 15
    coverage["combined", "2026-09"]["coverage_pct"] = 60
    assert theme_trends(months, coverage).set_index("month").at["2026-10", "signal"] == "insufficient_coverage"


def validate_contracts(data):
    validate_ai_contract()
    ids = pd.DataFrame({"source": ["review"] * 6,
                        "original_merchant_id": [" ls_001 ", "001-POS", "1-POS", "M-001", "001", None]})
    candidates = match_merchants(ids)
    assert candidates.proposed_standardized_merchant_id.iloc[:3].tolist() == ["LS-001", "LS-001", "POS-1"]
    assert candidates.proposed_standardized_merchant_id.iloc[[3, 5]].isna().all()
    assert candidates.proposed_standardized_merchant_id.iat[4] == "BARE-001"
    assert match_merchants(ids, False).proposed_standardized_merchant_id.iat[1] == "POS-001"
    crosswalk = pd.DataFrame({"source": ["review"], "original_merchant_id": ["M-001"],
                              "official_merchant_id": ["authority-1"]})
    assert match_merchants(ids, crosswalk=crosswalk).proposed_standardized_merchant_id.dropna().tolist() == ["authority-1"]
    review_ids = pd.DataFrame({
        "source": ["review"] * 6,
        "original_merchant_id": [" ls_040123 ", "40123-POS", "M-40123", "40123", "l_040123", None],
    })
    review_groups = group_five_digit_cores(match_merchants(review_ids))
    assert review_groups.merchant_numeric_core.iloc[:5].tolist() == ["040123", "40123", "40123", "40123", "040123"]
    assert review_groups.proposed_standardized_merchant_id.dropna().tolist() == ["LS-40123"] * 5
    assert review_groups.merchant_match_status.tolist() == ["provisional_numeric_core"] * 5 + ["missing"]
    unified, enriched, metrics = run(data)
    assert len(unified) == len(enriched) == 5000
    assert (unified.date_status.eq("valid")).all()
    assert unified.score.notna().sum() == 2600
    standardized = unified.standardized_score_0_100
    assert standardized.notna().equals(unified.score.notna())
    five_point = unified.score_type.isin(["rating", "csat"])
    nps = unified.score_type.eq("nps").fillna(False)
    assert standardized[five_point].eq((unified.loc[five_point, "score"] - 1) * 25).all()
    assert standardized[nps].eq(unified.loc[nps, "score"] * 10).all()
    assert metrics["quality"].exact_duplicates_removed.sum() == 0
    compare = metrics["merchant_comparison"].set_index("mode")
    assert compare.multi_channel.to_dict() == {"enabled": 709, "disabled": 603, "five_digit": 611}
    assert compare.at["five_digit", "observed_groups"] == 647
    assert metrics["ai_coverage"].eligible_text.sum() == 4876
    coverage = metrics["ai_coverage"].set_index("source")
    assert coverage.eligible.to_dict() == {"support": 2112, "survey": 1476, "review": 1000}
    assert coverage.unique_pairs.to_dict() == {"support": 409, "survey": 73, "review": 206}
    assert coverage.unclassified.sum() == 4588 and coverage.labeled.sum() == 0
    eda = build_eda(data, unified, metrics)["tables"]
    populations = eda["overview"]["Population reconciliation"]
    assert populations[["raw", "cleaned", "analytical"]].sum().tolist() == [5000, 5000, 4588]
    assert len(eda["profiling"]["Raw field profile"]) == 29
    assert eda["quality"]["Raw and cleaned reconciliation"].missing_id_raw.sum() == 182
    assert eda["trends"]["Weekly feedback"].events.sum() == 5000
    assert eda["scores"]["Pooled 0–100 frequency"].events.sum() == 2600
    pooled = eda["satisfaction"]["Overall standardized satisfaction"].iloc[0]
    assert pooled.n == 2600 and pooled["mean"] == round(float(standardized.mean()), 2)
    assert pooled["median"] == 75
    roles = eda["satisfaction"]["By respondent role"].set_index("segment")
    role_scores = unified.loc[unified.source.eq("survey")].groupby("respondent_role").standardized_score_0_100
    pd.testing.assert_series_equal(roles["mean"], role_scores.mean().round(2),
                                   check_names=False, check_dtype=False, check_index_type=False)
    role_instruments = eda["satisfaction"]["Native and standardized scores by respondent role"]
    pooled_roles = role_instruments.loc[role_instruments.measure.eq("standardized")].set_index("segment")
    pd.testing.assert_frame_equal(pooled_roles[["n", "mean", "median"]], roles[["n", "mean", "median"]],
                                  check_dtype=False)
    owner_csat = unified.loc[unified.respondent_role.eq("owner") & unified.score_type.eq("csat"), "score"]
    owner_csat_summary = role_instruments.query("segment == 'owner' and measure == 'csat'").iloc[0]
    assert owner_csat_summary.n == owner_csat.count()
    assert owner_csat_summary["mean"] == round(float(owner_csat.mean()), 2)
    assert owner_csat_summary["median"] == owner_csat.median()
    candidates = eda["merchants"]["Candidate group detail"]
    frequency = eda["merchants"]["Observed groups by event count"]
    assert candidates.proposed_standardized_merchant_id.is_unique
    assert candidates.proposed_standardized_merchant_id.str.fullmatch(r"LS-[0-9]{5}").all()
    assert candidates.events.eq(candidates[["support", "survey", "review"]].sum(axis=1)).all()
    assert len(candidates) == frequency.observed_groups.sum() == compare.at["five_digit", "observed_groups"]
    assert candidates.events.sum() == frequency.total_events.sum() == compare.at["five_digit", "grouped_events"]
    messages = pd.DataFrame({
        "feedback_text": ["Thanks!", "Thanks, but the reader stopped working.", "Can't take payments."],
        "support_automated_closure": [False, False, False],
        "support_duplicate_status": ["not_flagged"] * 3,
    })
    assert analytical_exclusion_reason(messages).isna().tolist() == [False, True, True]
    with TemporaryDirectory() as scratch:
        private = Path(scratch)
        export(private, unified, enriched, metrics, local=True)
        review = read_csv(private / "cleaned_merge_feedback.csv")
        assert review.columns.tolist() == REVIEW_COLUMNS
        assert len(review) == 5000 and not review.duplicated(["source", "source_record_id"]).any()
        assert review.merchant_numeric_core.str.startswith("0").sum() == 884
        assert review.original_time_utc.ne("").sum() == 2400
        auto_reply = review.source.eq("support") & review.feedback_text.str.match(AUTO_REPLY, case=False)
        assert auto_reply.sum() == 69 and review.loc[auto_reply, "support_automated_closure"].eq("True").all()
        assert review.support_duplicate_status.value_counts().to_dict() == {
            "not_flagged": 2232, "flagged_duplicate": 87, "missed_duplicate": 81, "": 2600,
        }
        assert set(candidates.proposed_standardized_merchant_id) == (
            set(review.proposed_standardized_merchant_id) - {""}
        )
        analytical = read_csv(private / "analytical_data.csv")
        assert analytical.shape == (4588, len(REVIEW_COLUMNS))
        assert analytical.source.value_counts().to_dict() == {"support": 2112, "survey": 1476, "review": 1000}
        assert analytical_exclusion_reason(analytical).isna().all()
        pd.testing.assert_frame_equal(
            analytical, review.loc[analytical_exclusion_reason(review).isna()].reset_index(drop=True)
        )
    print("Passed: fixture AI schema, evidence, privacy, review, severity and join checks.")
    print("Passed: leading-zero linkage, missing and unresolved IDs, mode switch and official override.")
    print("Passed: 5,000 events, 2,600 validated and rescaled scores, and matching sensitivity.")
    print("Passed: 33-column private review export with original ID padding, UTC times, and duplicate categories.")
    print("Passed: analytical feedback excludes duplicate, automated and low-information events.")
    print("Passed: EDA source profiles, population totals, weekly counts and pooled satisfaction.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parent / "data")
    validate_contracts(parser.parse_args().data)
