"""
Tests for ai_router.service._apply_confidence_threshold.

Covers every row of the PRD 4.3 table plus the boundary/edge cases that
table doesn't spell out explicitly (exact threshold values, thin-gap
downgrade, empty results). These thresholds are documented hypotheses
(PRD 4.3 note), these tests lock in the CURRENT behavior so recalibrating
CONFIDENT_THRESHOLD/AMBIGUOUS_FLOOR/THIN_GAP_THRESHOLD later is a deliberate,
visible change to this file, not a silent behavior drift.
"""

import pytest

from src.ai_router.schemas import MatchConfidence
from src.ai_router.service import _apply_confidence_threshold


def make_match(entry_id: str, category_label: str, similarity: float) -> dict:
    return {"entry_id": entry_id, "category_label": category_label, "similarity": similarity}


class TestNoMatch:
    def test_empty_results_is_no_match(self):
        result = _apply_confidence_threshold([])
        assert result.confidence == MatchConfidence.NO_MATCH
        assert result.candidates == []

    def test_top_score_below_0_5_is_no_match(self):
        matches = [make_match("e1", "Tier 1 Financial App", 0.49)]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.NO_MATCH
        assert result.candidates == []

    def test_top_score_far_below_floor_is_no_match(self):
        matches = [make_match("e1", "Social Media", 0.1)]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.NO_MATCH


class TestAmbiguous:
    def test_score_in_0_5_to_0_85_band_is_ambiguous(self):
        matches = [
            make_match("e1", "Tier 1 Financial App", 0.7),
            make_match("e2", "Tier 2 Financial App", 0.65),
            make_match("e3", "E-commerce", 0.6),
        ]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.AMBIGUOUS
        assert len(result.candidates) == 3

    def test_returns_at_most_3_candidates(self):
        matches = [
            make_match(f"e{i}", f"Category {i}", 0.6 - i * 0.01) for i in range(5)
        ]
        result = _apply_confidence_threshold(matches)
        assert len(result.candidates) <= 3

    def test_exactly_at_0_5_floor_is_ambiguous_not_no_match(self):
        # PRD 4.3 table: "0.5-0.85" band is inclusive at the lower bound.
        matches = [make_match("e1", "Category A", 0.5)]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.AMBIGUOUS

    def test_high_top_score_but_thin_gap_downgrades_to_ambiguous(self):
        # top score alone would qualify as CONFIDENT, but rank-2 is too close.
        matches = [
            make_match("e1", "Tier 1 Financial App", 0.90),
            make_match("e2", "Tier 2 Financial App", 0.87),  # gap = 0.03 < 0.05
        ]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.AMBIGUOUS
        assert len(result.candidates) == 2


class TestConfident:
    def test_high_score_with_clear_gap_is_confident(self):
        matches = [
            make_match("e1", "Tier 1 Financial App", 0.95),
            make_match("e2", "Tier 2 Financial App", 0.60),
        ]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.CONFIDENT
        assert len(result.candidates) == 1
        assert result.candidates[0].uuid == "e1"
        assert result.candidates[0].category_label == "Tier 1 Financial App"

    def test_exactly_at_0_85_with_clear_gap_is_confident(self):
        matches = [
            make_match("e1", "Category A", 0.85),
            make_match("e2", "Category B", 0.5),
        ]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.CONFIDENT

    def test_single_high_score_result_no_rank2_is_confident(self):
        # No second candidate at all: nothing to compute a gap against,
        # should not crash and should be treated as confident.
        matches = [make_match("e1", "Category A", 0.9)]
        result = _apply_confidence_threshold(matches)
        assert result.confidence == MatchConfidence.CONFIDENT
        assert len(result.candidates) == 1


class TestNeverLeaksExtraFields:
    def test_confident_result_only_exposes_uuid_and_category_label(self):
        matches = [make_match("e1", "Tier 1 Financial App", 0.95)]
        result = _apply_confidence_threshold(matches)
        candidate = result.candidates[0]
        # HITL (PRD 4.4): /vault/query must never surface ciphertext or the
        # raw similarity score to the client, only uuid + category_label.
        assert set(candidate.model_dump().keys()) == {"uuid", "category_label"}