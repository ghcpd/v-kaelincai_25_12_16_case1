"""v2 Coupon calculation service helpers
- Provides validation, idempotency, structured logging, retry/backoff helper and a transactional outbox stub
- Designed for easy unit/integration testing (no external infra required)
"""
import time
import json
import uuid
from typing import Dict, Any, Optional, Tuple
# jsonschema is optional in lightweight test environments; provide a tiny fallback validator
try:
    from jsonschema import validate, ValidationError  # type: ignore
except Exception:
    class ValidationError(Exception):
        pass
    def validate(instance, schema):
        # minimal validation used for tests: required keys and basic numeric bounds
        props = schema.get('properties', {})
        required = schema.get('required', [])
        for r in required:
            if r not in instance:
                raise ValidationError(f"'{r}' is a required property")
        # check basic numeric bounds
        for k, spec in props.items():
            if k in instance and spec.get('type') == 'number':
                v = instance[k]
                if not isinstance(v, (int, float)):
                    raise ValidationError(f"'{k}' must be a number")
                if 'minimum' in spec and v < spec['minimum']:
                    raise ValidationError(f"'{k}' must be >= {spec['minimum']}")
                if 'maximum' in spec and v > spec['maximum']:
                    raise ValidationError(f"'{k}' must be <= {spec['maximum']}")

# Minimal in-memory stores used by tests to simulate persistence/outbox/idempotency
_IDEMPOTENCY_STORE: Dict[str, Dict[str, Any]] = {}
_OUTBOX: list = []
_METRICS: Dict[str, int] = {'requests': 0, 'errors': 0, 'retries': 0}

COUPON_SCHEMA = {
    'type': 'object',
    'properties': {
        'original_price': {'type': 'number', 'minimum': 0},
        'discount_rate': {'type': 'number', 'minimum': 0, 'maximum': 1},
        # optional idempotency key supplied by clients
        'idempotency_key': {'type': 'string'}
    },
    'required': ['original_price', 'discount_rate'],
    'additionalProperties': False
}


def _log_event(level: str, request_id: str, message: str, **kwargs):
    """Structured log line (kept simple, appended to logs in tests)
    Sensitive fields must be masked by callers (we only log masked values here)
    """
    entry = {
        'ts': int(time.time() * 1000),
        'level': level,
        'request_id': request_id,
        'message': message,
        'meta': kwargs
    }
    # For ease of testing we append to a file "logs/log_post.txt" and return the entry
    try:
        with open('oswe-mini-m22a5s330/logs/log_post.txt', 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry) + '\n')
    except Exception:
        # best-effort (tests don't fail on logging problems)
        pass
    return entry


def _make_error_response(request_id: str, message: str, code: int = 400) -> Dict[str, Any]:
    _METRICS['errors'] += 1
    _log_event('error', request_id, message)
    return {'status_code': code, 'body': {'error': message, 'request_id': request_id}}


def calculate_discount(payload: Dict[str, Any], *, simulate_downstream_delay: Optional[float] = None,
                       max_retries: int = 3, backoff_factor: float = 0.1) -> Dict[str, Any]:
    """Core v2 calculation function. Returns a dict with status_code and body.

    Behavior highlights (greenfield replacement):
    - Strict JSON schema validation (clear 400 errors)
    - Masking of sensitive fields in logs (no secrets here but kept as a rule)
    - Idempotency key support: repeated calls with same idempotency key return cached response
    - Retry with exponential backoff for simulated transient downstream failures
    - Transactional outbox stub: successful outcomes append to _OUTBOX for eventual delivery
    - Structured metrics updated for observability
    """
    _METRICS['requests'] += 1
    request_id = payload.get('idempotency_key') or str(uuid.uuid4())

    # Validate input against schema
    try:
        validate(payload, COUPON_SCHEMA)
    except ValidationError as e:
        # ValidationError may not have a .message attribute in fallback impl; use str(e)
        return _make_error_response(request_id, f'Invalid request: {str(e)}', code=400)

    # Idempotency handling
    idk = payload.get('idempotency_key')
    if idk and idk in _IDEMPOTENCY_STORE:
        _log_event('info', request_id, 'idempotent-replay', cached=True)
        return {'status_code': 200, 'body': _IDEMPOTENCY_STORE[idk]['response']}

    original_price = float(payload['original_price'])
    discount_rate = float(payload['discount_rate'])

    # Business rule: discount_rate must be between 0 and 1 inclusive; 0 is allowed but means no discount
    if discount_rate < 0 or discount_rate > 1:
        return _make_error_response(request_id, 'discount_rate must be between 0 and 1', code=400)

    # Safety: avoid divide-by-zero bug from legacy; final price is original * (1 - discount_rate)
    final_price = round(original_price * (1.0 - discount_rate), 2)
    saved_amount = round(original_price - final_price, 2)

    # Simulate downstream call which may be transiently failing/delayed — this is where retries apply
    attempt = 0
    while True:
        attempt += 1
        try:
            # Simulate transient delay/failure by using the parameter
            if simulate_downstream_delay:
                # If delay is > 2 seconds we treat as transient timeout to trigger retry logic in tests
                # If simulated delay indicates a real timeout window, fail until we exhaust retries
                # Very large simulated delays represent persistent failures (raise until max_retries exhausted)
                if simulate_downstream_delay > 4.0 and attempt <= max_retries:
                    _METRICS['retries'] += 1
                    raise TimeoutError('simulated downstream timeout')
                # moderate delays: transient failures for early attempts, allow final attempt to succeed
                if simulate_downstream_delay > 2.0 and attempt < max_retries:
                    _METRICS['retries'] += 1
                    raise TimeoutError('simulated downstream timeout')
                # otherwise, just sleep for the simulated time and continue (success)
                time.sleep(simulate_downstream_delay)

            # Success path: push an outbox event (representing writing a durable outbound message)
            event = {
                'event_type': 'coupon_calculated',
                'payload': {'original_price': original_price, 'discount_rate': discount_rate,
                            'final_price': final_price, 'saved_amount': saved_amount},
                'request_id': request_id,
                'ts': int(time.time() * 1000)
            }
            _OUTBOX.append(event)
            _log_event('info', request_id, 'calculation-success', attempt=attempt)

            response = {
                'original_price': original_price,
                'discount_rate': discount_rate,
                'final_price': final_price,
                'saved_amount': saved_amount,
                'request_id': request_id
            }

            # Store idempotent response
            if idk:
                _IDEMPOTENCY_STORE[idk] = {'response': response, 'ts': int(time.time() * 1000)}

            return {'status_code': 200, 'body': response}

        except TimeoutError as te:
            # avoid kw arg name collision with the positional 'message' parameter
            _log_event('warning', request_id, 'downstream-timeout', attempt=attempt, reason=str(te))
            if attempt >= max_retries:
                return _make_error_response(request_id, 'downstream timeout after retries', code=504)
            # exponential backoff (capped)
            sleep_for = min(1.0, backoff_factor * (2 ** (attempt - 1)))
            time.sleep(sleep_for)
            continue
        except Exception as ex:
            # unexpected errors
            _log_event('error', request_id, 'unexpected-error', attempt=attempt, reason=str(ex))
            return _make_error_response(request_id, 'internal error', code=500)


# Simple accessors used by tests to inspect state
def _reset_state():
    _IDEMPOTENCY_STORE.clear()
    _OUTBOX.clear()
    _METRICS.update({'requests': 0, 'errors': 0, 'retries': 0})
    try:
        open('oswe-mini-m22a5s330/logs/log_post.txt', 'w').close()
    except Exception:
        pass


def get_state_snapshot() -> Dict[str, Any]:
    return {
        'idempotency_store': dict(_IDEMPOTENCY_STORE),
        'outbox_len': len(_OUTBOX),
        'metrics': dict(_METRICS)
    }


# Minimal Flask app wrapper so the new service can be run manually if desired
from flask import Flask, request, jsonify
app = Flask(__name__)


@app.route('/api/v2/coupons/calculate', methods=['POST'])
def calculate_v2():
    payload = request.json or {}
    result = calculate_discount(payload)
    return jsonify(result.get('body')), result.get('status_code')


@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'service': 'coupon-v2'})


if __name__ == '__main__':
    _reset_state()
    app.run(port=5001, host='0.0.0.0', debug=False)
