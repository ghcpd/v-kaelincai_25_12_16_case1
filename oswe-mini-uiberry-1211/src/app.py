import sqlite3
import threading
import time
import json
import os
import uuid
import logging
from datetime import datetime, timedelta
from flask import Flask, request, jsonify
import requests

# logging
LOG_PATH = os.path.join(os.path.dirname(__file__), '..', 'logs', 'log_post.txt')
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
logging.basicConfig(level=logging.INFO, filename=LOG_PATH, format='%(message)s')

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'app.db')
CALENDAR_URL = 'http://127.0.0.1:5001/book'
WORKER_SLEEP = 1.0
MAX_RETRIES = 5
WORKER_TIMEOUT = 3.0  # seconds per outbound call
CIRCUIT_BREAKER_THRESHOLD = 3  # failures to open
CIRCUIT_BREAKER_RESET = 10  # seconds

app = Flask(__name__)

lock = threading.Lock()

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute('''
    CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id TEXT,
        status TEXT,
        idempotency_key TEXT UNIQUE,
        payload TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    ''')
    cur.execute('''
    CREATE TABLE IF NOT EXISTS outbox (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER,
        payload TEXT,
        attempts INTEGER DEFAULT 0,
        next_retry_at TEXT,
        status TEXT DEFAULT 'pending'
    )
    ''')
    cur.execute('''
    CREATE TABLE IF NOT EXISTS circuit (
        id INTEGER PRIMARY KEY CHECK (id=1),
        failures INTEGER DEFAULT 0,
        opened_at TEXT
    )
    ''')
    cur.execute("INSERT OR IGNORE INTO circuit (id, failures, opened_at) VALUES (1,0,NULL)")
    conn.commit()
    conn.close()

init_db()

# Helper DB functions

def db_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/appointments', methods=['POST'])
def create_appointment():
    idempotency = request.headers.get('Idempotency-Key')
    request_id = request.headers.get('X-Request-ID') or str(uuid.uuid4())
    body = request.get_json() or {}
    # attach request id to payload for traceability
    body['request_id'] = request_id
    client_id = body.get('client_id')
    payload = json.dumps(body)
    now = datetime.utcnow().isoformat()
    conn = db_conn()
    cur = conn.cursor()
    # log incoming create
    logging.info(json.dumps({'ts': now, 'event': 'create_received', 'request_id': request_id, 'idempotency_key': idempotency, 'client_id': client_id}))
    if idempotency:
        cur.execute('SELECT * FROM appointments WHERE idempotency_key = ?', (idempotency,))
        row = cur.fetchone()
        if row:
            return jsonify({'appointment_id': row['id'], 'status': row['status'], 'idempotency_key': idempotency, 'request_id': request_id}), 200
    cur.execute('INSERT INTO appointments (client_id, status, idempotency_key, payload, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)',
                (client_id, 'pending', idempotency, payload, now, now))
    appointment_id = cur.lastrowid
    # Add to outbox
    out_payload = json.dumps({'appointment_id': appointment_id, 'body': body})
    cur.execute('INSERT INTO outbox (appointment_id, payload, attempts, next_retry_at, status) VALUES (?, ?, 0, ?, ?)', (appointment_id, out_payload, now, 'pending'))
    conn.commit()
    conn.close()
    logging.info(json.dumps({'ts': datetime.utcnow().isoformat(), 'event': 'create_enqueued', 'request_id': request_id, 'appointment_id': appointment_id}))
    return jsonify({'appointment_id': appointment_id, 'status': 'pending', 'idempotency_key': idempotency, 'request_id': request_id}), 201

@app.route('/appointments/<int:appt_id>', methods=['GET'])
def get_appointment(appt_id):
    conn = db_conn()
    cur = conn.cursor()
    cur.execute('SELECT * FROM appointments WHERE id = ?', (appt_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'appointment_id': row['id'], 'status': row['status'], 'payload': json.loads(row['payload'])})

# Circuit breaker helpers

def circuit_open():
    conn = db_conn()
    cur = conn.cursor()
    cur.execute('SELECT failures, opened_at FROM circuit WHERE id=1')
    row = cur.fetchone()
    conn.close()
    if row['opened_at']:
        opened_at = datetime.fromisoformat(row['opened_at'])
        if (datetime.utcnow() - opened_at).total_seconds() > CIRCUIT_BREAKER_RESET:
            # reset
            conn = db_conn()
            cur = conn.cursor()
            cur.execute('UPDATE circuit SET failures=0, opened_at=NULL WHERE id=1')
            conn.commit()
            conn.close()
            return False
        else:
            return True
    return False

def record_failure_and_maybe_open():
    conn = db_conn()
    cur = conn.cursor()
    cur.execute('SELECT failures FROM circuit WHERE id=1')
    row = cur.fetchone()
    failures = row['failures'] + 1
    opened_at = None
    if failures >= CIRCUIT_BREAKER_THRESHOLD:
        opened_at = datetime.utcnow().isoformat()
    cur.execute('UPDATE circuit SET failures=?, opened_at=? WHERE id=1', (failures, opened_at))
    conn.commit()
    conn.close()

def record_success_and_reset():
    conn = db_conn()
    cur = conn.cursor()
    cur.execute('UPDATE circuit SET failures=0, opened_at=NULL WHERE id=1')
    conn.commit()
    conn.close()

# Outbox worker

def outbox_worker_once():
    if circuit_open():
        # circuit open, skip sending
        return
    conn = db_conn()
    cur = conn.cursor()
    now = datetime.utcnow().isoformat()
    cur.execute("SELECT * FROM outbox WHERE status='pending' AND (next_retry_at IS NULL OR next_retry_at<=?) ORDER BY id LIMIT 1", (now,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return
    out_id = row['id']
    appt_id = row['appointment_id']
    payload = json.loads(row['payload'])
    attempts = row['attempts']
    request_id = payload.get('body', {}).get('request_id')
    logging.info(json.dumps({'ts': now, 'event': 'outbox_send_attempt', 'request_id': request_id, 'appointment_id': appt_id, 'attempts': attempts}))
    try:
        # outbound call with timeout
        resp = requests.post(CALENDAR_URL, json=payload, timeout=WORKER_TIMEOUT)
        if resp.status_code == 200:
            # mark appointment scheduled
            cur.execute('UPDATE appointments SET status=?, updated_at=? WHERE id=?', ('scheduled', now, appt_id))
            cur.execute('UPDATE outbox SET status=?, attempts=? WHERE id=?', ('sent', attempts+1, out_id))
            conn.commit()
            conn.close()
            record_success_and_reset()
            logging.info(json.dumps({'ts': datetime.utcnow().isoformat(), 'event': 'outbox_sent', 'request_id': request_id, 'appointment_id': appt_id, 'attempts': attempts+1}))
            return
        else:
            # failure
            record_failure_and_maybe_open()
            next_retry = (datetime.utcnow() + timedelta(seconds=2 ** min(attempts, 6))).isoformat()
            cur.execute('UPDATE outbox SET attempts=?, next_retry_at=? WHERE id=?', (attempts+1, next_retry, out_id))
            cur.execute('UPDATE appointments SET status=?, updated_at=? WHERE id=?', ('retrying', now, appt_id))
            conn.commit()
            logging.info(json.dumps({'ts': datetime.utcnow().isoformat(), 'event': 'outbox_send_failure', 'request_id': request_id, 'appointment_id': appt_id, 'attempts': attempts+1, 'next_retry': next_retry, 'status_code': resp.status_code}))
    except Exception as e:
        # timeout or connection errors
        record_failure_and_maybe_open()
        next_retry = (datetime.utcnow() + timedelta(seconds=2 ** min(attempts, 6))).isoformat()
        cur.execute('UPDATE outbox SET attempts=?, next_retry_at=? WHERE id=?', (attempts+1, next_retry, out_id))
        cur.execute('UPDATE appointments SET status=?, updated_at=? WHERE id=?', ('retrying', now, appt_id))
        conn.commit()
        logging.info(json.dumps({'ts': datetime.utcnow().isoformat(), 'event': 'outbox_send_exception', 'request_id': request_id, 'appointment_id': appt_id, 'attempts': attempts+1, 'next_retry': next_retry, 'error': str(e)}))
    finally:
        conn.close()


def outbox_worker_loop():
    while True:
        try:
            outbox_worker_once()
        except Exception:
            pass
        time.sleep(WORKER_SLEEP)

# start worker in a daemon thread
worker_thread = threading.Thread(target=outbox_worker_loop, daemon=True)
worker_thread.start()

if __name__ == '__main__':
    app.run(port=5000)
