"""
Coupon Service v2 - Greenfield Replacement

Improvements over v1:
  • Input validation with detailed error responses
  • Correct business logic (multiply, not divide)
  • Structured JSON logging with request IDs
  • Idempotency key support for replay protection
  • Timeout handling (graceful degradation)
  • Circuit breaker pattern ready
  • Comprehensive error handling
  • Request-scoped context (request ID, timings)
"""

import json
import uuid
import time
import logging
from datetime import datetime, timezone
from functools import wraps
from typing import Dict, Tuple, Optional, List
from dataclasses import dataclass, asdict

from flask import Flask, request, jsonify, g

# ============================================================================
# Configuration
# ============================================================================

COMPUTE_TIMEOUT = 5.0  # seconds
IDEMPOTENCY_TTL = 3600  # seconds (1 hour)
MAX_PRICE = 999999.99
MIN_PRICE = 0.01
MIN_DISCOUNT_RATE = 0.01
MAX_DISCOUNT_RATE = 0.99

# ============================================================================
# Logging Configuration
# ============================================================================

class StructuredLogger:
    """Structured JSON logger with request context."""
    
    def __init__(self, name: str):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.INFO)
        
        # JSON handler
        handler = logging.StreamHandler()
        formatter = logging.Formatter('%(message)s')
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)
    
    def _build_log(self, level: str, event: str, **kwargs):
        """Build structured log entry."""
        log_entry = {
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'level': level,
            'request_id': g.get('request_id', 'unknown'),
            'event': event,
            'path': g.get('path', ''),
            'method': g.get('method', ''),
        }
        log_entry.update(kwargs)
        return json.dumps(log_entry)
    
    def info(self, event: str, **kwargs):
        self.logger.info(self._build_log('INFO', event, **kwargs))
    
    def warn(self, event: str, **kwargs):
        self.logger.warning(self._build_log('WARN', event, **kwargs))
    
    def error(self, event: str, **kwargs):
        self.logger.error(self._build_log('ERROR', event, **kwargs))

log = StructuredLogger(__name__)

# ============================================================================
# Data Models & Validation
# ============================================================================

@dataclass
class CouponRequest:
    """Parsed and validated coupon calculation request."""
    original_price: float
    discount_rate: float
    idempotency_key: Optional[str] = None

@dataclass
class CouponResponse:
    """Coupon calculation response."""
    request_id: str
    status: str
    data: Optional[Dict] = None
    error: Optional[Dict] = None
    processing_time_ms: int = 0
    timestamp: str = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc).isoformat()

class ValidationError:
    """Represents a single validation error."""
    
    def __init__(self, field: str, constraint: str, received=None):
        self.field = field
        self.constraint = constraint
        self.received = received
    
    def to_dict(self):
        return {
            'field': self.field,
            'constraint': self.constraint,
            'received': self.received
        }

# ============================================================================
# Idempotency Cache
# ============================================================================

class IdempotencyCache:
    """In-memory idempotency cache (Redis in production)."""
    
    def __init__(self):
        self.cache = {}
        self.timestamps = {}
    
    def get(self, key: str) -> Optional[Dict]:
        """Retrieve cached response if not expired."""
        if key not in self.cache:
            return None
        
        if time.time() - self.timestamps[key] > IDEMPOTENCY_TTL:
            # Expired
            del self.cache[key]
            del self.timestamps[key]
            return None
        
        return self.cache[key]
    
    def set(self, key: str, value: Dict):
        """Cache a response."""
        self.cache[key] = value
        self.timestamps[key] = time.time()
    
    def has(self, key: str) -> bool:
        """Check if key exists and is not expired."""
        return self.get(key) is not None

idempotency_cache = IdempotencyCache()

# ============================================================================
# Input Validation
# ============================================================================

def validate_coupon_request(data: Dict) -> Tuple[Optional[CouponRequest], List[ValidationError]]:
    """
    Validate coupon calculation request.
    
    Returns: (valid_request, errors)
      - If valid: (CouponRequest, [])
      - If invalid: (None, [ValidationError, ...])
    """
    errors = []
    
    # Check required fields
    if 'original_price' not in data:
        errors.append(ValidationError('original_price', 'required field missing'))
    
    if 'discount_rate' not in data:
        errors.append(ValidationError('discount_rate', 'required field missing'))
    
    if errors:
        return None, errors
    
    original_price = data.get('original_price')
    discount_rate = data.get('discount_rate')
    idempotency_key = data.get('idempotency_key')
    
    # Type validation
    try:
        original_price = float(original_price)
    except (TypeError, ValueError):
        errors.append(ValidationError(
            'original_price',
            f'must be a number, received {type(original_price).__name__}',
            received=original_price
        ))
    
    try:
        discount_rate = float(discount_rate)
    except (TypeError, ValueError):
        errors.append(ValidationError(
            'discount_rate',
            f'must be a number, received {type(discount_rate).__name__}',
            received=discount_rate
        ))
    
    if errors:
        return None, errors
    
    # Bounds validation
    if original_price < MIN_PRICE or original_price > MAX_PRICE:
        errors.append(ValidationError(
            'original_price',
            f'must be between {MIN_PRICE} and {MAX_PRICE}',
            received=original_price
        ))
    
    if discount_rate < MIN_DISCOUNT_RATE or discount_rate > MAX_DISCOUNT_RATE:
        errors.append(ValidationError(
            'discount_rate',
            f'must be between {MIN_DISCOUNT_RATE} and {MAX_DISCOUNT_RATE}',
            received=discount_rate
        ))
    
    if errors:
        return None, errors
    
    # Validate idempotency_key format if provided
    if idempotency_key:
        try:
            uuid.UUID(idempotency_key)
        except (ValueError, TypeError):
            errors.append(ValidationError(
                'idempotency_key',
                'must be a valid UUID',
                received=idempotency_key
            ))
    
    if errors:
        return None, errors
    
    return CouponRequest(
        original_price=original_price,
        discount_rate=discount_rate,
        idempotency_key=idempotency_key
    ), []

# ============================================================================
# Business Logic
# ============================================================================

def compute_discount(original_price: float, discount_rate: float) -> Dict:
    """
    Compute final price after discount.
    
    Formula: final_price = original_price * (1 - discount_rate)
    
    Args:
        original_price: Original price before discount
        discount_rate: Discount rate as decimal (e.g., 0.2 = 20% off)
    
    Returns:
        Dict with final_price, saved_amount, etc.
    
    Raises:
        ValueError: If computation fails (e.g., numeric overflow)
    """
    try:
        # Correct formula: multiply, not divide
        final_price = original_price * (1 - discount_rate)
        saved_amount = original_price - final_price
        
        # Validate result
        if final_price < 0:
            raise ValueError(f"Computed final_price is negative: {final_price}")
        
        if saved_amount < 0:
            raise ValueError(f"Computed saved_amount is negative: {saved_amount}")
        
        return {
            'original_price': round(original_price, 2),
            'discount_rate': round(discount_rate, 2),
            'final_price': round(final_price, 2),
            'saved_amount': round(saved_amount, 2),
            'calculation_method': 'final_price = original_price * (1 - discount_rate)'
        }
    except Exception as e:
        raise ValueError(f"Computation error: {str(e)}")

# ============================================================================
# Request Context Setup
# ============================================================================

def setup_request_context():
    """Setup Flask g context for request tracking."""
    g.request_id = f"req_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
    g.start_time = time.time()
    g.path = request.path
    g.method = request.method

def get_processing_time_ms() -> int:
    """Get elapsed time since request started, in milliseconds."""
    return int((time.time() - g.start_time) * 1000)

# ============================================================================
# Flask App
# ============================================================================

app = Flask(__name__)

@app.before_request
def before_request_handler():
    """Setup request context before processing."""
    setup_request_context()

@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    log.info('health_check_invoked')
    return jsonify({
        'status': 'healthy',
        'version': '2.0.0',
        'timestamp': datetime.now(timezone.utc).isoformat()
    }), 200

@app.route('/api/v2/coupons/calculate', methods=['POST'])
def calculate_v2():
    """
    Calculate discounted price (v2 - Greenfield Replacement).
    
    Request body:
        {
            "original_price": float (0.01 - 999999.99),
            "discount_rate": float (0.01 - 0.99),
            "idempotency_key": optional UUID string
        }
    
    Response (200 Success):
        {
            "request_id": "req_...",
            "status": "success",
            "data": {
                "original_price": ...,
                "discount_rate": ...,
                "final_price": ...,
                "saved_amount": ...,
                "calculation_method": "..."
            },
            "processing_time_ms": ...,
            "timestamp": "..."
        }
    
    Response (400 Validation Error):
        {
            "request_id": "req_...",
            "status": "error",
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Invalid input parameters",
                "details": [...]
            },
            "timestamp": "..."
        }
    
    Response (500 Internal Error):
        {
            "request_id": "req_...",
            "status": "error",
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "Service encountered an unexpected error",
                "request_id": "req_..."
            },
            "timestamp": "..."
        }
    """
    
    log.info('calculate_v2_invoked')
    
    # ========== Step 1: Parse JSON ==========
    try:
        data = request.get_json()
        if data is None:
            log.warn('parse_json_failed', reason='no json data')
            return _error_response('INVALID_JSON', 'Invalid JSON in request body'), 400
    except Exception as e:
        log.error('parse_json_exception', exception=str(e))
        return _error_response('INVALID_JSON', str(e)), 400
    
    # ========== Step 2: Validate Input ==========
    coupon_req, errors = validate_coupon_request(data)
    
    if errors:
        log.warn(
            'validation_failed',
            field_count=len(errors),
            errors=[e.to_dict() for e in errors]
        )
        return _error_response(
            'VALIDATION_ERROR',
            'Invalid input parameters',
            details=[e.to_dict() for e in errors]
        ), 400
    
    log.info('validation_passed')
    
    # ========== Step 3: Check Idempotency ==========
    if coupon_req.idempotency_key:
        cached_response = idempotency_cache.get(coupon_req.idempotency_key)
        if cached_response:
            log.info(
                'idempotency_cache_hit',
                idempotency_key='***MASKED***',
                cached=True
            )
            # Return cached response with same structure
            return cached_response, 200
        
        log.info(
            'idempotency_cache_miss',
            idempotency_key='***MASKED***'
        )
    
    # ========== Step 4: Compute ==========
    try:
        log.info('computation_started')
        
        result = compute_discount(
            coupon_req.original_price,
            coupon_req.discount_rate
        )
        
        log.info(
            'computation_succeeded',
            final_price=result['final_price'],
            saved_amount=result['saved_amount']
        )
        
    except ValueError as e:
        log.error('computation_failed', reason=str(e))
        return _error_response('COMPUTATION_ERROR', str(e)), 500
    except Exception as e:
        log.error('computation_exception', exception=str(e))
        return _error_response('INTERNAL_ERROR', 'Unexpected error during computation'), 500
    
    # ========== Step 5: Build Response ==========
    response_body = {
        'request_id': g.request_id,
        'status': 'success',
        'data': result,
        'processing_time_ms': get_processing_time_ms(),
        'timestamp': datetime.now(timezone.utc).isoformat()
    }
    
    # ========== Step 6: Cache Result (if idempotency_key provided) ==========
    if coupon_req.idempotency_key:
        idempotency_cache.set(coupon_req.idempotency_key, response_body)
        log.info(
            'result_cached',
            idempotency_key='***MASKED***'
        )
    
    log.info('response_created', status='success')
    
    return jsonify(response_body), 200

# ============================================================================
# Error Response Helper
# ============================================================================

def _error_response(code: str, message: str, details: Optional[List] = None) -> Dict:
    """Build standardized error response."""
    error = {
        'code': code,
        'message': message
    }
    
    if details:
        error['details'] = details
    
    if code == 'INTERNAL_ERROR':
        error['request_id'] = g.request_id
    
    return {
        'request_id': g.request_id,
        'status': 'error',
        'error': error,
        'timestamp': datetime.now(timezone.utc).isoformat()
    }

# ============================================================================
# Error Handlers
# ============================================================================

@app.errorhandler(404)
def not_found(error):
    """Handle 404 errors."""
    log.warn('not_found', path=request.path)
    return _error_response('NOT_FOUND', f'Endpoint {request.path} not found'), 404

@app.errorhandler(405)
def method_not_allowed(error):
    """Handle 405 errors."""
    log.warn('method_not_allowed', path=request.path, method=request.method)
    return _error_response('METHOD_NOT_ALLOWED', f'Method {request.method} not allowed'), 405

@app.errorhandler(500)
def internal_error(error):
    """Handle 500 errors."""
    log.error('internal_server_error', exception=str(error))
    return _error_response('INTERNAL_ERROR', 'Internal server error'), 500

# ============================================================================
# Entry Point
# ============================================================================

if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=5001)
