import pytest
from pydantic import ValidationError

from job_aggregator.application.ai import EvidenceList, EvidenceValue


def test_ai_value_requires_evidence() -> None:
    with pytest.raises(ValidationError):
        EvidenceValue(value="Senior", confidence=0.9)


def test_ai_list_requires_evidence() -> None:
    with pytest.raises(ValidationError):
        EvidenceList(values=["Python"], confidence=0.9)
