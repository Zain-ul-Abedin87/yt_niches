from backend.app.config import Settings


def test_llm_disabled_by_default():
    # Decision 2026-12-14: Qwen 3 4B stays installed but unused.
    assert Settings(_env_file=None).llm_enabled is False


def test_derived_metrics_off_by_default():
    assert Settings(_env_file=None).derived_metrics_approved is False
