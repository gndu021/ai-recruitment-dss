"""Uncertainty helpers (evaluation/stats.py) and the intervals they add to the evaluation reports."""
import pytest

from evaluation.stats import cluster_bootstrap, fmt_ci, fmt_pp, paired_bootstrap_gap, wilson


def test_wilson_known_values():
    assert wilson(51, 54) == (0.8489, 0.9809)
    assert wilson(10, 10) == (0.7225, 1.0)          # no failure observed is not proof of 100%
    assert wilson(0, 5) == (0.0, 0.4345)
    assert wilson(0, 0) is None


def test_cluster_bootstrap_is_reproducible_and_brackets_the_estimate():
    clusters = [(9, 10), (8, 10), (10, 10), (7, 10), (10, 10), (9, 10)]
    ci = cluster_bootstrap(clusters)
    assert ci == cluster_bootstrap(clusters)       # fixed seed
    assert ci[0] <= 53 / 60 <= ci[1]


def test_cluster_bootstrap_without_variation_falls_back_to_wilson():
    assert cluster_bootstrap([(5, 5), (3, 3), (4, 4)]) == wilson(12, 12)
    assert cluster_bootstrap([(0, 0)]) is None


def test_paired_gap():
    same = [(9, 10), (8, 10), (7, 10)]
    assert paired_bootstrap_gap(same, same) == (0.0, 0.0)
    worse = [(n - 2, d) for n, d in same]
    lo, hi = paired_bootstrap_gap(same, worse)
    assert lo <= -0.2 <= hi


def test_formatting():
    assert fmt_ci((0.8489, 0.9809)) == "84.9–98.1%"
    assert fmt_ci(None) == "–"
    assert fmt_pp((-0.143, 0.0)) == "-14.3 to +0.0 pp"


@pytest.mark.parametrize("key", ["wer", "speaker_word_accuracy", "boundary_precision", "boundary_recall",
                                 "turn_start_within_1s", "uncertain_segment_share"])
def test_stt_report_carries_intervals(key):
    from app import config
    from evaluation.stt_baseline import evaluate, load_cases
    r = evaluate(load_cases(config.OPENAI_STT_MODEL), config.OPENAI_STT_MODEL)
    lo, hi = r["intervals"][key]
    assert lo <= r["summary"][key] <= hi
