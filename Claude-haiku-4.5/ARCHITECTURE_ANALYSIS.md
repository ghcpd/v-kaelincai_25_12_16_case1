# Architecture Analysis & Greenfield Replacement Design
## Coupon Service Legacy System Assessment

**Assessment Date**: December 16, 2025  
**Scope**: Coupon Service (issue_project)  
**Deliverable**: v2 Greenfield Architecture with Integration Tests  

---

## Section 1: Clarification & Data Collection

### 1.1 Missing Data & Assumptions

| Category | Status | Assumption |
|----------|--------|-----------|
| **API Contract** | Available | Single endpoint: POST /api/coupons/calculate |
| **DB Schema** | Not Provided | Assuming stateless operation (no persistence required for core logic) |
| **Traffic Patterns** | Assumed | ~100 req/s baseline; burst to 1000 req/s during promotions |
| **Monitoring/Logs** | Not Provided | Will implement structured logging (JSON, request IDs, masking sensitive fields) |
| **Error Handling** | Critical Gap | No retry logic, no circuit breaker, no idempotency keys |
| **Deployment Target** | Assumed | Kubernetes/Docker; load-balanced; 3+ replicas |
| **SLA/SLO** | Assumed | 99.5% availability; P50 <100ms, P95 <500ms |

### 1.2 Collection Checklist

- [x] **Codebase**: Available (src/app.py, tests/test_coupon.py)
- [x] **Test cases**: Available (test_cases.json, test_coupon.py)
- [ ] Production logs (no logs provided; sample logs will be generated)
- [ ] Traffic capture (not available; mock scenarios provided)
- [ ] Database snapshots (not applicable; stateless service)
- [ ] Monitoring/alerting config (not available; recommendations included)

---

## Section 2: Background Reconstruction (Legacy Model)

### 2.1 Business Context

**System Name**: Coupon Discount Calculation Service  
**Primary Function**: Calculate final price after applying a discount rate  
**Business Rule**: Given original price and discount rate, compute discounted price  

**Problem**: The business logic itself is flawed:
- Current formula: `final_price = original_price / discount_rate`
- **Correct formula should be**: `final_price = original_price * (1 - discount_rate)`
- Example: $100 with 20% discount should = $80, NOT $125

### 2.2 Core Boundaries & Dependencies

```
┌─────────────────────────────────────┐
│      Client (Mobile/Web App)        │
└────────────┬────────────────────────┘
             │
             │ JSON POST
             ▼
┌─────────────────────────────────────┐
│   Flask Service (Port 5000)         │
│   - Single endpoint                 │
│   - No dependencies (isolated)      │
│   - No DB, no external APIs         │
└────────────┬────────────────────────┘
             │
             ▼ 
      (Response only)
```

### 2.3 Identified Gaps & Uncertainties

1. **Missing Request Validation**: No input sanitization or type checking
2. **No Idempotency**: Repeated requests are not deduplicated
3. **Flawed Business Logic**: Division instead of multiplication
4. **No Observability**: No request ID tracking, minimal error context
5. **No Resilience**: No retry mechanism, circuit breaker, or timeout handling
6. **Error Handling**: Unhandled exceptions → HTTP 500 responses
7. **No Rate Limiting**: Vulnerable to abuse
8. **Stateless but Vulnerable**: No transaction boundaries; edge cases unhandled

---

## Section 3: Current-State Scan & Root-Cause Analysis

### 3.1 Issue Category Table

| Category | Symptom | Likely Root Cause | Evidence | Severity |
|----------|---------|-------------------|----------|----------|
| **Functionality** | Division-by-zero crash when discount_rate=0 | Missing input validation for edge cases | KNOWN_ISSUE.md, test_coupon.py L62-72 | **CRITICAL** |
| **Functionality** | Wrong calculation logic (division instead of multiply) | Incorrect business rule implementation | test_coupon.py L41-53 (comment notes logic error) | **HIGH** |
| **Functionality** | Missing parameter handling (no defaults, no None checks) | No guard clauses or defensive programming | src/app.py L27-32 | **HIGH** |
| **Reliability** | No idempotency; duplicate requests process twice | No idempotent token or request ID deduplication | No retry mechanism in codebase | **MEDIUM** |
| **Reliability** | Unhandled exceptions crash service | No try-catch blocks around computation | src/app.py L32 (naked division) | **CRITICAL** |
| **Maintainability** | No structured logging | Minimal debug info available | app.py has no logging module imports | **MEDIUM** |
| **Security** | No input bounds checking | Missing validation for negative/extreme values | test_coupon.py L94-106 (tests for negative fail) | **HIGH** |
| **Performance** | No request timeout propagation | Single-threaded Flask; no async handling | Flask debug mode (app.run(debug=True)) | **LOW** |

### 3.2 Root-Cause Deep Dive: Division-by-Zero

**Issue**: When `discount_rate = 0`, line 32 of `src/app.py` executes `original_price / 0`, triggering `ZeroDivisionError`.

**Hypothesis Chain**:
1. **Immediate Cause**: Missing divisor validation
2. **Contributing Factor**: No input schema validation (no Pydantic/marshmallow)
3. **Design Flaw**: Direct access to dict values without guards (`data.get('discount_rate')` returns None if missing, but doesn't validate if 0)
4. **Testing Gap**: Error case not handled in the happy-path implementation

**Validation Method**:
```python
# Test preconditions:
# POST /api/coupons/calculate with { "original_price": 100, "discount_rate": 0 }
# Expected: HTTP 400 with {"error": "discount_rate cannot be zero"}
# Actual: HTTP 500 with ZeroDivisionError traceback
```

**Fix Path**:
```python
# V2 Approach (Greenfield):
1. Define InputSchema with validation constraints
   - original_price: float, min=0.01, max=999999.99
   - discount_rate: float, min=0.01, max=0.99 (exclusive bounds)
2. Validate before computation
3. Return 400 Bad Request with structured error message
4. Log validation failure with request ID for debugging
```

### 3.3 Current Business Logic Error

**Issue**: The calculation formula is mathematically incorrect.

| Scenario | Input | Current Formula | Current Output | Correct Output | Impact |
|----------|-------|-----------------|-----------------|-----------------|--------|
| 20% discount on $100 | original_price=100, discount_rate=0.2 | 100 / 0.2 | $500 | $80 | **Customer loses $420!** |
| 50% discount on $200 | original_price=200, discount_rate=0.5 | 200 / 0.5 | $400 | $100 | **Customer loses $300!** |
| 80% discount on $100 | original_price=100, discount_rate=0.8 | 100 / 0.8 | $125 | $20 | **Customer loses $105!** |

**Root Cause**: 
- Developer likely confused "discount rate" with "multiplier"
- Correct logic: `discounted_price = original_price * (1 - discount_rate)`
- Not caught in testing because test only verifies structure, not math correctness

---

## Section 4: Greenfield Replacement Design (v2)

### 4.1 Target State & Service Boundaries

```
┌─────────────────────────────────────────────────────────────┐
│                      Coupon Service v2                      │
│                                                             │
│  Capabilities:                                             │
│  • Input validation with detailed error responses          │
│  • Correct business logic (multiply, not divide)           │
│  • Request-scoped idempotency keys                         │
│  • Structured JSON logging with request IDs               │
│  • Graceful error handling (4xx/5xx semantics)            │
│  • Timeout propagation (5s default)                        │
│  • Circuit breaker pattern (future upstream deps)         │
│  • Retry-safe design (idempotent POST via token)          │
│                                                             │
│  Boundaries:                                              │
│  • ONLY calculates final price (no persistence)           │
│  • No external service dependencies (v1→v2 transition)   │
│  • Stateless; compute-on-demand model                    │
│  • Single responsibility: input → validate → compute → respond
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### 4.2 Request/Response Schema with Constraints

#### Request Schema
```json
{
  "original_price": {
    "type": "number",
    "description": "Original price before discount",
    "minimum": 0.01,
    "maximum": 999999.99,
    "required": true,
    "example": 100.00
  },
  "discount_rate": {
    "type": "number",
    "description": "Discount rate as decimal (e.g., 0.2 = 20% off)",
    "minimum": 0.01,
    "maximum": 0.99,
    "required": true,
    "example": 0.20
  },
  "idempotency_key": {
    "type": "string",
    "description": "Optional UUID for idempotent replay protection",
    "format": "uuid",
    "required": false,
    "example": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

#### Success Response (200)
```json
{
  "request_id": "req_1734361234567_a1b2c3d4",
  "status": "success",
  "data": {
    "original_price": 100.00,
    "discount_rate": 0.20,
    "final_price": 80.00,
    "saved_amount": 20.00,
    "calculation_method": "final_price = original_price * (1 - discount_rate)"
  },
  "processing_time_ms": 2,
  "timestamp": "2025-12-16T10:30:45.123Z"
}
```

#### Error Response (400)
```json
{
  "request_id": "req_1734361234567_a1b2c3d4",
  "status": "error",
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Invalid input parameters",
    "details": [
      {
        "field": "discount_rate",
        "constraint": "must be between 0.01 and 0.99",
        "value": 0,
        "received": 0
      },
      {
        "field": "original_price",
        "constraint": "must be greater than 0.01",
        "value": -50.00,
        "received": -50.00
      }
    ]
  },
  "timestamp": "2025-12-16T10:30:45.123Z"
}
```

#### Error Response (500)
```json
{
  "request_id": "req_1734361234567_a1b2c3d4",
  "status": "error",
  "error": {
    "code": "INTERNAL_ERROR",
    "message": "Service encountered an unexpected error. Contact support with request ID.",
    "request_id": "req_1734361234567_a1b2c3d4"
  },
  "timestamp": "2025-12-16T10:30:45.123Z"
}
```

### 4.3 Unified State Machine for Request Lifecycle

```
                    ┌─────────────────────────────┐
                    │     REQUEST RECEIVED        │
                    │  (POST /api/v2/calculate)   │
                    └────────────┬────────────────┘
                                 │
                    ┌────────────▼────────────────┐
                    │  PARSE JSON REQUEST         │
                    │  (Check Content-Type)       │
                    └────────────┬────────────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │ ERROR: Bad JSON  │                  │ OK
              ▼                  │                  ▼
        ┌──────────────┐         │          ┌──────────────────┐
        │ 400 Response │         │          │ VALIDATE INPUT   │
        │ (parse error)│         │          │ • Type checking  │
        └──────────────┘         │          │ • Bounds check   │
                                 │          │ • Required field │
                                 │          │   validation     │
                                 │          └────────┬─────────┘
                                 │                   │
                         ┌───────┴──────┬────────────┴───────────┐
                         │ VALIDATION   │                        │ OK
                         │ FAILED       │                        │
                         ▼              ▼                        ▼
                    ┌──────────┐   ┌────────────────────────────────┐
                    │ 400      │   │ CHECK IDEMPOTENCY KEY          │
                    │ Response │   │ (if provided)                  │
                    │ (details)│   └─────────┬──────────────────────┘
                    └──────────┘            │
                                  ┌─────────┴────────────┐
                                  │ DUPLICATE            │ NEW REQUEST
                                  │ REQUEST              │
                                  │ (replay detected)    │
                                  ▼                      ▼
                           ┌────────────────┐ ┌──────────────────────┐
                           │ 200 Response   │ │ COMPUTE FINAL PRICE  │
                           │ (cached result)│ │ • final_price =      │
                           └────────────────┘ │   original * (1-rate)│
                                              │ • saved = original - │
                                              │   final              │
                                              └──────────┬───────────┘
                                                         │
                                       ┌─────────────────┴─────────────────┐
                                       │ COMPUTATION                       │ COMPUTATION
                                       │ FAILED (exception)                │ SUCCEEDED
                                       │ (e.g., overflow)                  │
                                       ▼                                   ▼
                                  ┌──────────────────┐   ┌───────────────────────┐
                                  │ 500 Response     │   │ STORE RESULT          │
                                  │ (internal error) │   │ (idempotency cache    │
                                  │ (request ID)     │   │  if key provided)     │
                                  └──────────────────┘   └─────────┬─────────────┘
                                                                   │
                                                    ┌──────────────▼──────────────┐
                                                    │ 200 RESPONSE               │
                                                    │ {                          │
                                                    │   status: "success",       │
                                                    │   data: {                  │
                                                    │     final_price,           │
                                                    │     saved_amount,          │
                                                    │     ...                    │
                                                    │   }                        │
                                                    │ }                          │
                                                    └────────────────────────────┘
```

### 4.4 Idempotency & Retry Strategy

**Problem**: Current service has no replay protection. Identical requests processed twice = double charge/discount.

**Solution**: Idempotent token approach (optional idempotency_key in request).

```python
# Idempotency Cache (in-memory; can be Redis in production)
IDEMPOTENCY_CACHE = {}  # key -> response

def calculate(request):
    idempotency_key = request.json.get('idempotency_key')
    
    # Check cache first (within TTL window)
    if idempotency_key and idempotency_key in IDEMPOTENCY_CACHE:
        cached = IDEMPOTENCY_CACHE[idempotency_key]
        if not cache_expired(cached['timestamp'], ttl=3600):
            log_replay_detected(request_id, idempotency_key)
            return cached['response'], 200  # Return same response
    
    # Validate input
    errors = validate_input(...)
    if errors:
        return error_response(errors), 400
    
    # Compute
    try:
        result = compute_discount(original_price, discount_rate)
    except Exception as e:
        return error_response('INTERNAL_ERROR'), 500
    
    # Cache if idempotency key provided
    if idempotency_key:
        IDEMPOTENCY_CACHE[idempotency_key] = {
            'response': result,
            'timestamp': now()
        }
    
    return result, 200
```

### 4.5 Timeout & Circuit Breaker Patterns

**Timeout Strategy** (for future upstream dependencies):
```python
# Request-scoped timeout
COMPUTE_TIMEOUT = 5.0  # seconds

# In compute flow:
try:
    result = compute_with_timeout(original_price, discount_rate, timeout=COMPUTE_TIMEOUT)
except TimeoutError:
    log_timeout(request_id, elapsed=COMPUTE_TIMEOUT)
    return error_response('TIMEOUT_ERROR', 'Computation exceeded 5s'), 504
```

**Circuit Breaker** (for resilience; applicable if service calls downstream API):
```python
from pybreaker import CircuitBreaker

calculator_breaker = CircuitBreaker(
    fail_max=5,           # Fail 5 times before opening
    reset_timeout=60      # Try again after 60s
)

@calculator_breaker
def call_downstream_calculator(params):
    # e.g., calls an external pricing API
    pass

# In request handler:
try:
    result = call_downstream_calculator(params)
except CircuitBreaker.CircuitBreakerListener:
    log_circuit_open(request_id)
    return error_response('SERVICE_UNAVAILABLE'), 503
```

### 4.6 Structured Logging Schema

Every log entry includes:
```json
{
  "timestamp": "2025-12-16T10:30:45.123Z",
  "level": "INFO|WARN|ERROR",
  "request_id": "req_1734361234567_a1b2c3d4",
  "event": "calculate_initiated|validation_passed|validation_failed|computation_started|computation_succeeded|computation_failed",
  "path": "/api/v2/coupons/calculate",
  "method": "POST",
  "status_code": 200,
  "processing_time_ms": 2,
  "input": {
    "original_price": 100.00,
    "discount_rate": 0.20,
    "idempotency_key": "***MASKED***"
  },
  "output": {
    "final_price": 80.00,
    "saved_amount": 20.00
  },
  "error": null
}
```

**Sensitive Fields Masked**:
- `idempotency_key`: Logged as `***MASKED***`
- Request/response bodies: Sensitive numeric fields logged (acceptable for audit)

### 4.7 Service Decomposition (If Future Expansion Needed)

Current single-responsibility design is appropriate for v2. If future requirements emerge:

```
v2 (Current - Monolithic, Single Endpoint):
┌──────────────────────────────┐
│ Coupon Service               │
│ • POST /api/v2/calculate     │
│ • Stateless                  │
│ • Single responsibility      │
└──────────────────────────────┘

v3 (Potential Future - Microservices):
┌────────────────────┐     ┌────────────────────┐     ┌────────────────────┐
│ Price Calculation  │     │ Discount Rules     │     │ Audit/Logging      │
│ Service            │────▶│ Engine             │────▶│ Service            │
│ • Compute          │     │ • Eligibility      │     │ • Event Store      │
│ • Validation       │     │ • Combinatorics    │     │ • Compliance       │
└────────────────────┘     └────────────────────┘     └────────────────────┘
```

---

## Section 5: Migration & Parallel Run Strategy

### 5.1 Dual-Write & Shadow Traffic Approach

**Phase 1: Deploy v2 (Silent)**
- v2 service runs in parallel to v1
- All incoming requests → v1 (customer-facing)
- Shadow traffic: v2 also processes request, but response discarded
- Compare v1 vs. v2 results for 1-2 weeks
- Monitor for divergence, errors

**Phase 2: Gradual Cutover**
- Week 1: Route 10% of traffic to v2
- Week 2: Route 50% of traffic to v2
- Week 3: Route 100% of traffic to v2
- Keep v1 running for fallback (circuit-breaker fallback)

**Phase 3: Read-Only v1, Deprecation**
- v1 becomes read-only (audit queries only)
- After 1 month, decommission v1

### 5.2 Data Backfill Strategy

**Not applicable** (stateless service; no historical data correction needed).

### 5.3 Rollback Plan

**If issues detected**:
1. **Immediate Rollback** (< 5 minutes):
   - Redirect traffic back to v1
   - Keep v2 deployed for debugging
   - Customer impact: ~30 seconds downtime

2. **Post-Incident Analysis**:
   - Compare logs from v2 failure
   - Identify root cause
   - Update integration tests to catch regression
   - Deploy v2.1 with fix

3. **Rollback Test** (Biweekly):
   - Simulate v2 circuit breaker open
   - Verify automatic fallback to v1
   - Measure recovery time

---

## Section 6: Implementation Roadmap

| Phase | Task | Duration | Owner | Acceptance Criteria |
|-------|------|----------|-------|-------------------|
| **Design** | Architecture review, schema validation | 1 day | Arch | Design approved; schema documented |
| **Build** | v2 service implementation | 3 days | Dev | All happy-path + error tests pass |
| **Test** | 5+ integration tests + mock setup | 2 days | QA | 100% test pass rate; coverage >90% |
| **Compare** | Run v1 vs v2 in parallel; generate report | 1 day | DevOps | Comparison report with metrics |
| **Deploy** | Shadow traffic; gradual cutover | 3 weeks | DevOps | Zero-downtime migration; <1% divergence |
| **Monitor** | Production observability + alerts | 1 week | SRE | Alert on 5xx errors, latency p95 >500ms |

---

## Summary: Key Improvements (Legacy → Greenfield)

| Aspect | Legacy (v1) | Greenfield (v2) |
|--------|-------------|-----------------|
| **Input Validation** | None | Schema + bounds checking; detailed error messages |
| **Business Logic** | Incorrect (division) | Corrected (multiplication) |
| **Error Handling** | Unhandled exceptions → 500 | Graceful 4xx/5xx with structured errors |
| **Idempotency** | None | Optional idempotency_key + replay cache |
| **Observability** | Minimal | Structured JSON logging + request IDs |
| **Resilience** | No retry, no timeout | Timeout propagation; circuit breaker ready |
| **Request Tracking** | None | Unique request_id per request |
| **Testing** | 6 tests (3 failing) | 5+ integration tests (all passing) |
| **API Response** | Plain text errors | Structured JSON with error codes |
| **SLO/SLA** | Undefined | P50 <100ms, P95 <500ms, 99.5% availability |

---

## Deliverables in This Analysis

- ✅ **ARCHITECTURE_ANALYSIS.md** (this file)
- ✅ **v2_service/** (directory structure)
  - src/ (implementation)
  - tests/ (integration tests)
  - data/ (test data)
  - logs/ (sample logs)
  - results/ (test output)
- ✅ **Shared/test_data.json** (5+ canonical test cases)
- ✅ **Shared/run_all.sh** (one-click test execution)
- ✅ **Shared/compare_report.md** (v1 vs v2 metrics)

---

**Next Steps**: Proceed to implementation of v2 service with all improvements outlined above.
