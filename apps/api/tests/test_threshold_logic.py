"""
Tests for ai_router.service._select_categories_by_threshold (PRD 4.3, ADR 0014).
"""

from src.ai_router.schemas import CandidateEntry, MatchConfidence
from src.ai_router.service import _select_categories_by_threshold


def make_match(category_id: str, category_label: str, similarity: float) -> dict:
    return {
        "category_id": category_id,
        "category_label": category_label,
        "similarity": similarity,
    }


class TestNoMatch:
    def test_empty_results_is_no_match(self):
        confidence, selected = _select_categories_by_threshold([])
        assert confidence == MatchConfidence.NO_MATCH
        assert selected == []

    def test_top_score_below_0_5_is_no_match(self):
        matches = [make_match("c1", "Tier 1 Financial App", 0.49)]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.NO_MATCH
        assert selected == []

    def test_top_score_far_below_floor_is_no_match(self):
        matches = [make_match("c1", "Social Media", 0.1)]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.NO_MATCH


class TestAmbiguous:
    def test_score_in_0_5_to_0_85_band_is_ambiguous(self):
        matches = [
            make_match("c1", "Tier 1 Financial App", 0.7),
            make_match("c2", "Tier 2 Financial App", 0.65),
            make_match("c3", "E-commerce", 0.6),
        ]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.AMBIGUOUS
        assert len(selected) == 3

    def test_returns_at_most_3_categories(self):
        matches = [make_match(f"c{i}", f"Category {i}", 0.6 - i * 0.01) for i in range(5)]
        _, selected = _select_categories_by_threshold(matches)
        assert len(selected) <= 3

    def test_exactly_at_0_5_floor_is_ambiguous_not_no_match(self):
        matches = [make_match("c1", "Category A", 0.5)]
        confidence, _ = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.AMBIGUOUS

    def test_high_top_score_but_thin_gap_downgrades_to_ambiguous(self):
        matches = [
            make_match("c1", "Tier 1 Financial App", 0.90),
            make_match("c2", "Tier 2 Financial App", 0.87),
        ]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.AMBIGUOUS
        assert len(selected) == 2


class TestConfident:
    def test_high_score_with_clear_gap_is_confident(self):
        matches = [
            make_match("c1", "Tier 1 Financial App", 0.95),
            make_match("c2", "Tier 2 Financial App", 0.60),
        ]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.CONFIDENT
        assert len(selected) == 1
        assert selected[0]["category_id"] == "c1"

    def test_exactly_at_0_85_with_clear_gap_is_confident(self):
        matches = [
            make_match("c1", "Category A", 0.85),
            make_match("c2", "Category B", 0.5),
        ]
        confidence, _ = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.CONFIDENT

    def test_single_high_score_result_no_rank2_is_confident(self):
        matches = [make_match("c1", "Category A", 0.9)]
        confidence, selected = _select_categories_by_threshold(matches)
        assert confidence == MatchConfidence.CONFIDENT
        assert len(selected) == 1


class TestCandidateExposure:
    def test_candidate_schema_only_exposes_uuid_and_category_label(self):
        candidate = CandidateEntry(uuid="e1", category_label="Tier 1 Financial App")
        assert set(candidate.model_dump().keys()) == {"uuid", "category_label"}
