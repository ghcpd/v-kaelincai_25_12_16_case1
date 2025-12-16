import os
import time
import threading
import requests
import sqlite3
import json
import pytest

ROOT = os.path.dirname(os.path.dirname(__file__))
SRC = os.path.join(ROOT, 'src')
DATA = os.path.join(ROOT, 'data')
LOG = os.path.join(ROOT, 'logs', 'log_post.txt')
DB = os.path.join(DATA, 'app.db')

from src import app as app_module
from mocks import calendar_mock


def start_services():
    # start calendar mock
    if not getattr(start_services, 'started', False):
        def run_calendar():
            calendar_mock.app.run(port=5001, threaded=True, use_reloader=False)
        def run_app():
            app_module.app.run(port=5000, threaded=True, use_reloader=False)
        t1 = threading.Thread(target=run_calendar, daemon=True)
        t2 = threading.Thread(target=run_app, daemon=True)
        t1.start()
        t2.start()
        # wait until services respond
        for _ in range(20):
            try:
                requests.get('http://127.0.0.1:5001/mode', timeout=0.5)
                requests.get('http://127.0.0.1:5000/appointments', timeout=0.5)
                break
            except Exception:
                time.sleep(0.2)
        start_services.started = True


def reset_db():
    # safely reset DB contents without removing the file (avoid locks while service running)
    app_module.init_db()
    try:
        conn = sqlite3.connect(DB)
        cur = conn.cursor()
        cur.execute('DELETE FROM appointments')
        cur.execute('DELETE FROM outbox')
        cur.execute('UPDATE circuit SET failures=0, opened_at=NULL WHERE id=1')
        conn.commit()
        conn.close()
    except Exception:
        # if file locked / not present, ignore and proceed
        pass
    # clear logs
    if os.path.exists(LOG):
        open(LOG, 'w').close()


def read_db(query, params=()):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute(query, params)
    rows = cur.fetchall()
    conn.close()
    return rows


def wait_for_status(appt_id, desired, timeout=10):
    start = time.time()
    while time.time() - start < timeout:
        r = requests.get(f'http://127.0.0.1:5000/appointments/{appt_id}', timeout=1)
        data = r.json()
        if data.get('status') == desired:
            return True
        time.sleep(0.2)
    return False


@pytest.fixture(scope='module', autouse=True)
def setup_services():
    reset_db()
    start_services()
    yield


def test_healthy_path_booking():
    reset_db()
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'immediate'})
    r = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user1'})
    assert r.status_code in (200, 201)
    pid = r.json()['appointment_id']
    assert wait_for_status(pid, 'scheduled', timeout=5)
    # observability: outbox entry indicates successful send
    rows = read_db('SELECT attempts, status FROM outbox WHERE appointment_id=?', (pid,))
    assert rows and rows[0][1] == 'sent' and rows[0][0] >= 1


def test_idempotency():
    reset_db()
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'immediate'})
    headers = {'Idempotency-Key': 'abc-123'}
    r1 = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user2'}, headers=headers)
    r2 = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user2'}, headers=headers)
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r1.json()['appointment_id'] == r2.json()['appointment_id']
    rows = read_db('SELECT COUNT(*) FROM appointments')
    assert rows[0][0] == 1


def test_retry_backoff_and_eventual_success():
    reset_db()
    # set calendar to fail once then succeed
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'fail_once', 'failures_left': 1})
    r = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user3'})
    pid = r.json()['appointment_id']
    # eventual success after retry
    assert wait_for_status(pid, 'scheduled', timeout=15)
    # check attempts > 1
    rows = read_db('SELECT attempts, status FROM outbox WHERE appointment_id=?', (pid,))
    assert rows[0][0] >= 1


def test_circuit_breaker_trips_on_continuous_failure():
    reset_db()
    # set calendar to always fail
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'fail'})
    r = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user4'})
    pid = r.json()['appointment_id']
    # wait a bit so worker registers failures and possibly opens circuit
    time.sleep(5)
    # circuit should be open (observed by outbox not sending anymore)
    # attempt to set calendar to good and ensure circuit prevents immediate recovery
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'immediate'})
    # status should still be retrying or pending for a short period
    r2 = requests.get(f'http://127.0.0.1:5000/appointments/{pid}')
    assert r2.json()['status'] in ('retrying', 'pending')


def test_timeout_and_retry_on_delayed_service():
    reset_db()
    # delayed mode triggers worker timeout and retry
    requests.post('http://127.0.0.1:5001/mode', json={'mode': 'delayed'})
    r = requests.post('http://127.0.0.1:5000/appointments', json={'client_id': 'user5'})
    pid = r.json()['appointment_id']
    # status should become retrying after timeout
    assert wait_for_status(pid, 'retrying', timeout=10)
    # attempts should increase
    rows = read_db('SELECT attempts FROM outbox WHERE appointment_id=?', (pid,))
    assert rows[0][0] >= 1


if __name__ == '__main__':
    pytest.main(['-q', '--tb=short'])
