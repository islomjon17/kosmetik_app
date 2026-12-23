from django.test import override_settings

from apps.pipeline.services.identification import _decide
from apps.pipeline.services.schemas import Candidate, IdentificationResult


def test_out_of_scope_non_cosmetic():
    parsed = IdentificationResult(is_cosmetic=False, confidence=0.9, brand="Apple", name="iPhone")
    outcome = _decide(parsed, [])
    assert outcome["status"] == "out_of_scope"


def test_out_of_scope_perfume():
    parsed = IdentificationResult(
        is_cosmetic=True, confidence=0.9, brand="Chanel", name="No 5", category="other"
    )
    outcome = _decide(parsed, [])
    assert outcome["status"] == "out_of_scope"


@override_settings(IDENTIFY_CONFIDENCE_HIGH=0.75, IDENTIFY_CONFIDENCE_LOW=0.45)
def test_ambiguous_confidence():
    parsed = IdentificationResult(
        is_cosmetic=True,
        confidence=0.55,
        brand="Garnier",
        name="Micellar",
        category="skincare",
        candidates=[Candidate(brand="Garnier", name="Micellar Water", category="skincare")],
    )
    outcome = _decide(parsed, [])
    assert outcome["status"] == "ambiguous"


@override_settings(IDENTIFY_CONFIDENCE_HIGH=0.75, IDENTIFY_CONFIDENCE_LOW=0.45)
def test_identified_high_confidence():
    parsed = IdentificationResult(
        is_cosmetic=True,
        confidence=0.92,
        brand="CeraVe",
        name="Hydrating Cleanser",
        category="skincare",
        variant="236 ml",
    )
    outcome = _decide(parsed, [])
    assert outcome["status"] == "identified"
