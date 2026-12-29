import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from scripts import release


def test_release_rejects_stale_api_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["release", "--candidate"])
    Path("pyproject.toml").write_text('[project]\nversion = "1.0.1"')
    Path("apps/web").mkdir(parents=True)
    Path("apps/web/package.json").write_text('{"version": "1.0.1"}')
    Path("docs").mkdir()
    Path("docs/openapi.json").write_text('{"info":{"version":"1.0.0"}}')
    with pytest.raises(SystemExit, match="OpenAPI version mismatch"):
        release.main()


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


def test_review_cannot_move_to_a_different_benchmark(tmp_path: Path) -> None:
    report = release.read(release.REPORTS / "heldout-v4.json")
    record = tmp_path / "review.json"
    with pytest.raises(ValueError, match="outstanding"):
        release.check_review(report, record)
    result = {
        "report_sha256": release.fingerprint(report),
        "approved": True,
        "reviewed_ids": [c["id"] for c in report["cases"]],
    }
    record.write_text(json.dumps(result))
    release.check_review(report, record)
    report["threshold"] = 0.75
    with pytest.raises(ValueError, match="different"):
        release.check_review(report, record)


def test_operating_checks_reject_failed_searches_and_incomplete_samples(tmp_path: Path) -> None:
    frozen = release.read(release.REPORTS / "heldout-v4.json")
    timing = release.read(release.REPORTS / "performance.json")
    load = (release.REPORTS / "load.csv").read_text()
    (tmp_path / "load.csv").write_text(load)
    (tmp_path / "performance.json").write_text(json.dumps(timing))
    release.check_operations(tmp_path, frozen)
    lines = load.splitlines()
    fields = lines[-1].split(",")
    fields[3] = "1"
    (tmp_path / "load.csv").write_text("\n".join([*lines[:-1], ",".join(fields)]))
    with pytest.raises(ValueError, match="load"):
        release.check_operations(tmp_path, frozen)
    (tmp_path / "load.csv").write_text(load)
    timing["warm_samples"].pop()
    (tmp_path / "performance.json").write_text(json.dumps(timing))
    with pytest.raises(ValueError, match="samples"):
        release.check_operations(tmp_path, frozen)
