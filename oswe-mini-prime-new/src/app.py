import time
import uuid
import logging
import os
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field, ValidationError
from tenacity import retry, wait_exponential, stop_after_attempt, retry_if_exception_type

# Ensure logs directory exists (tests may run from different CWD)
LOG_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'logs'))
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, 'log_post.txt')

logger = logging.getLogger("appointment_service")
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(open(LOG_FILE,'a'))
# Use JSON-like structured messages (simple implementation)
formatter = logging.Formatter('{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message_id": "%(message_id)s", "message": "%(message)s"}')
handler.setFormatter(formatter)
logger.addHandler(handler)

class AppointmentRequest(BaseModel):
    appointment_id: str = Field(..., max_length=64)
    start: str
    end: str
    user_id: str
    metadata: Optional[Dict[str, Any]] = None

class OutboxEvent(BaseModel):
    event_id: str
    payload: Dict[str, Any]
    dispatched: bool = False

class InMemoryDB:
    def __init__(self):
        self.appointments: Dict[str, Dict[str, Any]] = {}
        self.idempotency_keys: Dict[str, str] = {}
        self.outbox: Dict[str, OutboxEvent] = {}

db = InMemoryDB()

# External calendar client - in production this would be an HTTP client
class CalendarError(Exception):
    pass

@retry(wait=wait_exponential(multiplier=0.2, min=0.2, max=2), stop=stop_after_attempt(3), retry=retry_if_exception_type(CalendarError))
def call_calendar_create(payload: Dict[str, Any]):
    # Expect a mock to replace this function in tests; by default we'll simulate success
    # Raise CalendarError to trigger retries
    if payload.get('simulate') == 'delay':
        time.sleep(1.5)
        return {'status': 'pending', 'calendar_event_id': str(uuid.uuid4())}
    if payload.get('simulate') == 'fail':
        raise CalendarError("calendar failed")
    return {'status': 'ok', 'calendar_event_id': str(uuid.uuid4())}


def log_with_message_id(level, message, message_id=None):
    if message_id is None:
        message_id = str(uuid.uuid4())
    extra = {'message_id': message_id}
    logger.log(level, message, extra=extra)
    return message_id


class AppointmentService:
    def create_appointment(self, req: AppointmentRequest, idempotency_key: Optional[str]=None, simulate=None):
        # Validate idempotency
        if idempotency_key and idempotency_key in db.idempotency_keys:
            prev_id = db.idempotency_keys[idempotency_key]
            log_with_message_id(logging.INFO, f"Idempotent replay for key {idempotency_key}, returning existing {prev_id}")
            return db.appointments[prev_id]

        message_id = log_with_message_id(logging.INFO, f"Creating appointment {req.appointment_id}")

        # Persist a local intent (write-ahead)
        db.appointments[req.appointment_id] = dict(
            appointment_id=req.appointment_id,
            start=req.start,
            end=req.end,
            user_id=req.user_id,
            status='creating',
            message_id=message_id
        )
        if idempotency_key:
            db.idempotency_keys[idempotency_key] = req.appointment_id

        # Add outbox event to guarantee eventual external side-effect
        ev = OutboxEvent(event_id=str(uuid.uuid4()), payload={'appointment_id': req.appointment_id, 'user_id': req.user_id, 'simulate': simulate})
        db.outbox[ev.event_id] = ev

        try:
            # Call calendar with retry/backoff. On failure we keep local state and rely on outbox to retry
            res = call_calendar_create({'appointment_id': req.appointment_id, 'simulate': simulate})
            db.appointments[req.appointment_id].update({'status': 'confirmed', 'calendar_event_id': res.get('calendar_event_id')})
            # mark outbox dispatched
            for e in db.outbox.values():
                if e.payload.get('appointment_id') == req.appointment_id:
                    e.dispatched = True
            log_with_message_id(logging.INFO, f"Appointment {req.appointment_id} confirmed")
        except Exception as e:
            # leave appointment in a recoverable state and rely on outbox (handles tenacity.RetryError and CalendarError)
            db.appointments[req.appointment_id].update({'status': 'pending', 'error': str(e)})
            log_with_message_id(logging.WARNING, f"Calendar call failed for {req.appointment_id}: {e}")

        return db.appointments[req.appointment_id]


# Helper for outbox processing (would be a background worker in production)
def dispatch_outbox():
    for eid, e in list(db.outbox.items()):
        if e.dispatched:
            continue
        try:
            res = call_calendar_create(e.payload)
            e.dispatched = True
            aid = e.payload.get('appointment_id')
            if aid in db.appointments:
                db.appointments[aid].update({'status': 'confirmed', 'calendar_event_id': res.get('calendar_event_id')})
            log_with_message_id(logging.INFO, f"Outbox dispatched {eid} for appointment {aid}")
        except Exception as ex:
            # Keep event for retry and log failure (handles tenacity.RetryError and CalendarError)
            log_with_message_id(logging.WARNING, f"Outbox dispatch failed for {eid}: {ex}")


# For simple local manual run
if __name__ == '__main__':
    s = AppointmentService()
    try:
        r = s.create_appointment(AppointmentRequest(appointment_id='a1', start='2025-12-16T09:00', end='2025-12-16T09:30', user_id='user1'))
        print('created', r)
        dispatch_outbox()
    except ValidationError as ve:
        print('validation', ve.json())
