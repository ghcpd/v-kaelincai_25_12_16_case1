# Appointment Booking System - Greenfield Replacement

## Overview
This is a greenfield replacement for the legacy coupon service, reimagined as an appointment booking system with robust error handling, idempotency, and state management.

## Architecture
- **Booking Service**: Handles appointment creation with state machine (init -> in-progress -> confirmed/failed)
- **Calendar Service**: Mock service for availability checks
- **Database**: SQLite with SQLAlchemy
- **API**: FastAPI with Pydantic validation

## Key Features
- Idempotent operations with request IDs
- Retry with exponential backoff
- Circuit breaker for external calls
- Saga pattern for compensation
- Structured logging with masked sensitive fields

## How to Run

1. Setup: `./setup.sh`
2. Run service: `python src/main.py`
3. Run tests: `./run_tests.sh`

## Limits
- Single instance, no horizontal scaling
- SQLite DB, not production-ready
- Mock calendar service

## Rollout Strategy
- Blue-green deployment
- Feature flags for gradual rollout
- Monitor metrics: success rate, latency, error rates