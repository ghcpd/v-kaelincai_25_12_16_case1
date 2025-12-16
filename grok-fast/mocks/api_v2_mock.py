# Appointment Booking API v2 Mock

This mock simulates the new appointment booking API for testing.

Endpoints:
- POST /api/v2/appointments/book - Book appointment (immediate response)
- GET /api/v2/appointments/{id} - Get appointment status
- POST /api/v2/appointments/{id}/cancel - Cancel appointment

Responses:
- immediate: Success
- pending: Processing
- delayed: Retry needed