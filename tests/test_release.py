from copy import deepcopy

import pytest

from scripts import release


def test_targets_require_real_denominators_and_use_unrounded_values() -> None:
    metrics = {key: {"value": limit, "n": 5} for key, limit in release.TARGETS.items()}
    assert release.misses(metrics) == []
    metrics["precision"]["n"] = 0
    metrics["citation_accuracy"]["value"] = 0.94999
    assert set(release.misses(metrics)) == {"precision", "citation_accuracy"}


def test_release_recomputes_the_labeled_metrics_instead_of_trusting_a_summary() -> None:
    version = release.read(release.REPORTS / "development-v4.json")
    release.validate(version, "development", 4)
    altered = deepcopy(version)
    altered["cases"][0]["answer"] = "Unrelated material"
    with pytest.raises(ValueError, match="answer"):
        release.validate(altered, "development", 4)
    altered = deepcopy(version)
    altered["cases"][0]["ranks"] = [0]
    with pytest.raises(ValueError, match="ranks"):
        release.validate(altered, "development", 4)
    altered = deepcopy(version)
    altered["metrics"]["precision"]["n"] = 0
    with pytest.raises(ValueError, match="summary"):
        release.validate(altered, "development", 4)
    altered = deepcopy(version)
    altered["cases"][1] = altered["cases"][0]
    with pytest.raises(ValueError, match="cases"):
        release.validate(altered, "development", 4)
