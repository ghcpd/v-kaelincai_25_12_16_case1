import json
import os
import time
import threading
from src.app import AppointmentService, AppointmentRequest, db, dispatch_outbox
from mocks import mock_calendar

# NOTE: tests exercise logic without starting the mock HTTP server; mocks can be run separately when desired.
# These tests are deterministic and simulate calendar responses via the `simulate` flag passed to service methods.

def load_test_cases():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    path = os.path.join(root, 'data', 'test_data.json')
    return json.load(open(path))


def test_healthy_path(tmp_path):
    db.__init__()
    s = AppointmentService()
    tc = load_test_cases()[0]
    r = s.create_appointment(AppointmentRequest(**tc['input']), idempotency_key=tc['idempotency_key'])
    assert r['status'] in ('creating', 'confirmed')
    # dispatch outbox to simulate eventual delivery
    dispatch_outbox()
    assert r['appointment_id'] in db.appointments


def test_idempotent_replay(tmp_path):
    db.__init__()
    s = AppointmentService()
    tcs = load_test_cases()
    first = s.create_appointment(AppointmentRequest(**tcs[0]['input']), idempotency_key=tcs[0]['idempotency_key'])
    second = s.create_appointment(AppointmentRequest(**tcs[1]['input']), idempotency_key=tcs[1]['idempotency_key'])
    assert first['appointment_id'] == second['appointment_id']


def test_calendar_delay_outbox(tmp_path):
    db.__init__()
    s = AppointmentService()
    tc = load_test_cases()[2]
    r = s.create_appointment(AppointmentRequest(**tc['input']), idempotency_key=tc['idempotency_key'], simulate='delay')
    assert db.appointments[tc['input']['appointment_id']]['status'] in ('pending','confirmed')
    # Dispatch outbox (simulate background worker)
    dispatch_outbox()
    assert db.appointments[tc['input']['appointment_id']]['status'] == 'confirmed'


def test_calendar_failure_compensation(tmp_path):
    db.__init__()
    s = AppointmentService()
    tc = load_test_cases()[3]
    r = s.create_appointment(AppointmentRequest(**tc['input']), idempotency_key=tc['idempotency_key'], simulate='fail')
    # After failure, appointment should be in pending with an error and outbox present
    a = db.appointments[tc['input']['appointment_id']]
    assert a['status'] == 'pending'
    assert any(not e.dispatched for e in db.outbox.values())


def test_concurrent_creates(tmp_path):
    db.__init__()
    s = AppointmentService()
    tc = load_test_cases()[4]
    # Simulate two threads creating same appointment id
    def create():
        try:
            s.create_appointment(AppointmentRequest(**tc['input']))
        except Exception:
            pass
    t1 = threading.Thread(target=create)
    t2 = threading.Thread(target=create)
    t1.start(); t2.start()
    t1.join(); t2.join()
    # Expect only one appointment stored
    assert len(db.appointments) == 1
