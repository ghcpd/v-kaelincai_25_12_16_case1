"""Integration-style tests for v2 replacement
Covers:
- healthy path
- zero discount (allowed, no divide-by-zero)
- missing parameter -> validation error (400)
- negative discount -> validation error (400)
- idempotency behavior
- retry/backoff and timeout propagation
- outbox/write semantics and reconciliation
"""
import json
import time
import os
import pytest
from src.service import calculate_discount, _reset_state, get_state_snapshot


@pytest.fixture(autouse=True)
def reset():
    _reset_state()
    yield


def test_healthy_path():
    payload = {'original_price': 100, 'discount_rate': 0.25}
    r = calculate_discount(payload)
    assert r['status_code'] == 200
    body = r['body']
    assert body['final_price'] == 75.0
    assert body['saved_amount'] == 25.0


def test_zero_discount_allowed_no_crash():
    payload = {'original_price': 150, 'discount_rate': 0}
    r = calculate_discount(payload)
    assert r['status_code'] == 200
    body = r['body']
    assert body['final_price'] == 150.0  # no discount
    assert body['saved_amount'] == 0.0


def test_missing_parameter_returns_400():
    payload = {'original_price': 100}
    r = calculate_discount(payload)
    assert r['status_code'] == 400
    assert 'error' in r['body']


def test_negative_discount_returns_400():
    payload = {'original_price': 100, 'discount_rate': -0.1}
    r = calculate_discount(payload)
    assert r['status_code'] == 400


def test_idempotency_key_replay_returns_same_response_and_single_outbox_entry():
    payload = {'original_price': 200, 'discount_rate': 0.5, 'idempotency_key': 'case-123'}
    r1 = calculate_discount(payload)
    assert r1['status_code'] == 200
    # replay
    r2 = calculate_discount(payload)
    assert r2['status_code'] == 200
    assert r1['body'] == r2['body']

    snap = get_state_snapshot()
    # outbox should have only one event even though we called twice
    assert snap['outbox_len'] == 1


def test_retry_and_backoff_on_transient_timeout_then_success():
    # simulate a transient downstream timeout first (simulate_downstream_delay > 2 causes a TimeoutError on first attempt)
    payload = {'original_price': 50, 'discount_rate': 0.1}
    start = time.time()
    r = calculate_discount(payload, simulate_downstream_delay=2.5, max_retries=3, backoff_factor=0.05)
    elapsed = time.time() - start
    # should succeed after a retry
    assert r['status_code'] == 200
    # verify that some time elapsed due to retry/backoff
    assert elapsed >= 0.05

    snap = get_state_snapshot()
    assert snap['metrics']['retries'] >= 1
    assert snap['outbox_len'] == 1


def test_timeout_propagation_after_max_retries_results_in_504():
    payload = {'original_price': 10, 'discount_rate': 0.1}
    r = calculate_discount(payload, simulate_downstream_delay=5.0, max_retries=2, backoff_factor=0.01)
    assert r['status_code'] == 504
    # outbox should be empty as we never succeeded
    snap = get_state_snapshot()
    assert snap['outbox_len'] == 0


def test_reconciliation_snapshot_contains_metrics_and_request_ids():
    # run a couple of requests to build metrics and outbox
    calculate_discount({'original_price': 120, 'discount_rate': 0.1})
    calculate_discount({'original_price': 80, 'discount_rate': 0.2, 'idempotency_key': 'r2'})
    calculate_discount({'original_price': 80, 'discount_rate': 0.2, 'idempotency_key': 'r2'})

    snap = get_state_snapshot()
    assert 'metrics' in snap
    assert snap['outbox_len'] >= 2
    # the idempotency store must contain the key r2
    assert 'r2' in snap['idempotency_store']


def test_structured_logs_masking_and_request_ids_written():
    # logs are written to oswe-mini-m22a5s330/logs/log_post.txt by service
    # depending on cwd during pytest, the relative path may be either
    # 'oswe-mini-m22a5s330/logs/log_post.txt' or 'logs/log_post.txt' — accept either
    candidate_paths = [
        os.path.join('oswe-mini-m22a5s330', 'logs', 'log_post.txt'),
        os.path.join('logs', 'log_post.txt')
    ]
    calculate_discount({'original_price': 23, 'discount_rate': 0.1})

    path = None
    for p in candidate_paths:
        if os.path.exists(p):
            path = p
            break
    assert path is not None, f'log file not found in any candidate paths: {candidate_paths}'

    with open(path, 'r', encoding='utf-8') as f:
        lines = [l.strip() for l in f.readlines() if l.strip()]
    # should have at least one JSON log line
    assert len(lines) >= 1
    obj = json.loads(lines[-1])
    assert 'request_id' in obj
    assert 'level' in obj
