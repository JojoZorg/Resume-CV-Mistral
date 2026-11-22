"""Tests for the LLM-assisted path using a stub provider (no network)."""
import pytest

import app.tailoring.tailor as tailor_mod
from app.schemas import TailorOptions
from app.tailoring.tailor import tailor_cv


class FakeProvider:
    """Mimics BaseProvider without any network calls."""

    def __init__(self, bullets_payload=None, summary_payload=None):
        self.bullets_payload = bullets_payload
        self.summary_payload = summary_payload

    def complete_json(self, system, user_prompt):
        if '"bullets"' in user_prompt:
            return self.bullets_payload or {"bullets": []}
        if '"summary"' in user_prompt:
            return self.summary_payload or {}
        return {}


@pytest.fixture
def stub_provider(monkeypatch):
    provider = FakeProvider(
        bullets_payload={
            "bullets": [
                # one valid rephrase with the correct source id...
                {"id": "exp-0#0", "text": "Built and scale python REST APIs serving 120 requests per second"},
                # ...one valid with an invented number (fabrication check must flag it via trace)
                {"id": "exp-0#1", "text": "Led a team of 3 junior developers"},
                # one with an unknown id -> must be rejected
                {"id": "made-up#9", "text": "Invented content that maps to nothing"},
            ]
        },
        summary_payload={
            "summary": "Backend engineer experienced with python, docker and postgres.",
            "source_ids": ["exp-0#0", "exp-0#2"],
        },
    )
    monkeypatch.setattr(tailor_mod, "get_provider", lambda: provider)
    return provider


def test_llm_path_rephrases_with_traceability(en_cv, en_jd, stub_provider):
    tailored, report = tailor_cv(en_cv, en_jd, TailorOptions())
    exp0 = tailored.experience[0]
    # the rephrased bullet landed and kept its trace
    b0 = next(b for e in tailored.experience for b in e.bullets
              if "exp-0#0" in b.source_ids)
    assert b0.text.startswith("Built and scale")
    # the invented-id bullet must NOT appear anywhere
    for e in tailored.experience:
        for b in e.bullets:
            assert "made-up#9" not in b.source_ids
            assert "Invented content" not in b.text
    # summary came from the stub and is traceable
    assert "Backend engineer" in tailored.summary
    assert "exp-0#0" in tailored.summary_source_ids


def test_llm_path_falls_back_to_original_on_garbage(en_cv, en_jd, monkeypatch):
    monkeypatch.setattr(
        tailor_mod, "get_provider",
        lambda: FakeProvider(bullets_payload={"unexpected": "shape"}))
    tailored, report = tailor_cv(en_cv, en_jd, TailorOptions())
    originals = dict(en_cv.all_bullets())
    all_texts = " ".join(b.text for e in tailored.experience for b in e.bullets)
    for sid, src in originals.items():
        exp_entry = next(e for e in en_cv.experience if sid.startswith(e.id))
        assert src in all_texts, f"original bullet {sid} lost when LLM failed"
    assert report.passed


def test_llm_path_raises_no_name_error(en_cv, en_jd, stub_provider):
    """Regression: free-variable NameError in _llm_rephrase_bullets genexpr."""
    try:
        tailored, _ = tailor_cv(en_cv, en_jd, TailorOptions())
    except NameError as exc:
        pytest.fail(f"NameError in LLM path: {exc}")
