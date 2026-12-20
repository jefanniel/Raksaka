"""
Tests for vault.schemas.VaultQueryRequest validation (PRD 4.5: anti
prompt-injection intra-user).

This deliberately duplicates test_query_schema_validation.py's test cases
against a different Pydantic class. VaultQueryRequest (vault/schemas.py) and
QueryRequest (ai_router/schemas.py) share the same validation logic by
convention, not by inheritance/shared code, so passing one file's tests
does not guarantee the other behaves the same. Keep both files in sync if
the validation rule ever changes in either place.
"""

import pytest
from pydantic import ValidationError

from src.vault.schemas import MAX_QUERY_PROMPT_LENGTH, VaultQueryRequest


class TestVaultQueryRequestValidation:
    def test_accepts_normal_prompt(self):
        req = VaultQueryRequest(prompt="find my BCA bank password")
        assert req.prompt == "find my BCA bank password"

    def test_strips_surrounding_whitespace(self):
        req = VaultQueryRequest(prompt="  find my email login  ")
        assert req.prompt == "find my email login"

    def test_rejects_empty_string(self):
        with pytest.raises(ValidationError):
            VaultQueryRequest(prompt="")

    def test_rejects_whitespace_only_string(self):
        with pytest.raises(ValidationError):
            VaultQueryRequest(prompt="     ")

    def test_rejects_prompt_exceeding_max_length(self):
        too_long = "a" * (MAX_QUERY_PROMPT_LENGTH + 1)
        with pytest.raises(ValidationError):
            VaultQueryRequest(prompt=too_long)

    def test_accepts_prompt_at_exactly_max_length(self):
        exactly_max = "a" * MAX_QUERY_PROMPT_LENGTH
        req = VaultQueryRequest(prompt=exactly_max)
        assert len(req.prompt) == MAX_QUERY_PROMPT_LENGTH

    def test_rejects_missing_prompt_field(self):
        with pytest.raises(ValidationError):
            VaultQueryRequest()