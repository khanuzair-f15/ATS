"""Offline unit tests for the S-3 adaptive batch controller (T-S3-02).

No database: the controller is driven with stubbed measurements and must
never leave its bounds, must require two consecutive clean batches to grow,
must shrink fast, and must seed/update its EWMA per SAFEGUARDS_DESIGN §5.3.
"""

from __future__ import annotations

import random

from jobindex.db.retention import (
    BATCH_SIZE_MAX,
    BATCH_SIZE_MIN,
    PAUSE_MS_MAX,
    PAUSE_MS_MIN,
    BatchController,
)


def clean(controller: BatchController, duration_ms: float = 500.0) -> None:
    controller.observe(duration_ms=duration_ms, rows_selected=50, lock_wait_ms=0.0)


def test_initial_state() -> None:
    controller = BatchController()
    assert controller.batch_size == 50
    assert controller.pause_ms == 250
    assert controller.consecutive_clean == 0
    assert controller.ewma_ms_per_row is None
    assert controller.target_ms == 2000


def test_shrink_fast_on_slow_batch() -> None:
    controller = BatchController()
    controller.observe(duration_ms=4000.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.batch_size == 25
    assert controller.pause_ms == 500
    assert controller.consecutive_clean == 0


def test_shrink_fast_on_lock_wait() -> None:
    controller = BatchController()
    controller.observe(duration_ms=100.0, rows_selected=50, lock_wait_ms=501.0)
    assert controller.batch_size == 25
    assert controller.pause_ms == 500


def test_shrink_fast_on_timeout() -> None:
    controller = BatchController()
    controller.observe(duration_ms=100.0, rows_selected=50, lock_wait_ms=0.0, timed_out=True)
    assert controller.batch_size == 25
    assert controller.pause_ms == 500


def test_shrink_floors_at_min_size_and_caps_pause() -> None:
    controller = BatchController()
    for _ in range(20):
        controller.observe(duration_ms=9999.0, rows_selected=50, lock_wait_ms=0.0)
        assert controller.batch_size >= BATCH_SIZE_MIN
        assert controller.pause_ms <= PAUSE_MS_MAX
    assert controller.batch_size == BATCH_SIZE_MIN
    assert controller.pause_ms == PAUSE_MS_MAX


def test_growth_requires_two_consecutive_clean_batches() -> None:
    controller = BatchController()
    clean(controller)
    assert controller.batch_size == 50  # one clean batch is not enough
    assert controller.consecutive_clean == 1
    clean(controller)
    assert controller.batch_size == 75  # ceil(50 * 1.5)
    assert controller.pause_ms == 125
    assert controller.consecutive_clean == 0


def test_hold_batch_breaks_clean_streak() -> None:
    controller = BatchController()
    clean(controller)
    # Hold: between 0.5x and 1.5x target, no lock pressure.
    controller.observe(duration_ms=1500.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.batch_size == 50
    assert controller.pause_ms == 250
    assert controller.consecutive_clean == 0
    clean(controller)
    assert controller.batch_size == 50  # streak restarted, still needs one more


def test_growth_caps_at_max_size_and_floors_pause() -> None:
    controller = BatchController()
    for _ in range(60):
        clean(controller)
        assert controller.batch_size <= BATCH_SIZE_MAX
        assert controller.pause_ms >= PAUSE_MS_MIN
    assert controller.batch_size == BATCH_SIZE_MAX
    assert controller.pause_ms == PAUSE_MS_MIN


def test_threshold_boundaries_are_strict() -> None:
    controller = BatchController()
    # duration exactly 1.5x target: not a shrink (strict >).
    controller.observe(duration_ms=3000.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.batch_size == 50
    # lock_wait exactly 500: not a shrink.
    controller.observe(duration_ms=100.0, rows_selected=50, lock_wait_ms=500.0)
    assert controller.batch_size == 50
    # duration exactly 0.5x target: not clean (strict <).
    controller.observe(duration_ms=1000.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.consecutive_clean == 0
    # lock_wait exactly 100: not clean.
    controller.observe(duration_ms=100.0, rows_selected=50, lock_wait_ms=100.0)
    assert controller.consecutive_clean == 0


def test_ewma_seeded_from_first_batch_and_updated() -> None:
    controller = BatchController()
    controller.observe(duration_ms=1000.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.ewma_ms_per_row == 20.0
    controller.observe(duration_ms=2000.0, rows_selected=50, lock_wait_ms=0.0)
    # 0.7 * 20 + 0.3 * 40 = 26
    assert controller.ewma_ms_per_row == 26.0


def test_ewma_not_poisoned_by_zero_row_timeout() -> None:
    controller = BatchController()
    controller.observe(duration_ms=1000.0, rows_selected=50, lock_wait_ms=0.0)
    controller.observe(duration_ms=2000.0, rows_selected=0, lock_wait_ms=0.0, timed_out=True)
    assert controller.ewma_ms_per_row == 20.0
    assert controller.batch_size == 25  # timeout still shrinks


def test_bounds_hold_under_random_measurements() -> None:
    rng = random.Random(20261208)  # noqa: S311 - seeded test data, not cryptographic
    controller = BatchController()
    for _ in range(1000):
        controller.observe(
            duration_ms=rng.uniform(0.0, 20000.0),
            rows_selected=rng.randint(0, 1000),
            lock_wait_ms=rng.uniform(0.0, 5000.0),
            timed_out=rng.random() < 0.1,
        )
        assert BATCH_SIZE_MIN <= controller.batch_size <= BATCH_SIZE_MAX
        assert PAUSE_MS_MIN <= controller.pause_ms <= PAUSE_MS_MAX
        assert controller.consecutive_clean >= 0


def test_stop_rule_runs_first_batch_without_measurement() -> None:
    controller = BatchController()
    assert controller.predicted_ms() is None
    assert controller.should_stop(elapsed_ms=999_999.0, budget_ms=1.0) is False


def test_stop_rule_predicts_overrun() -> None:
    controller = BatchController()
    controller.observe(duration_ms=1000.0, rows_selected=50, lock_wait_ms=0.0)
    assert controller.predicted_ms() == 1000.0  # 20 ms/row * 50
    assert controller.should_stop(elapsed_ms=19_000.0, budget_ms=20_000.0) is False
    assert controller.should_stop(elapsed_ms=19_001.0, budget_ms=20_000.0) is True


def test_state_snapshot() -> None:
    controller = BatchController()
    clean(controller)
    state = controller.state()
    assert state["batch_size"] == 50
    assert state["pause_ms"] == 250
    assert state["consecutive_clean"] == 1
    assert state["ewma_ms_per_row"] == 10.0
    assert state["target_ms"] == 2000
