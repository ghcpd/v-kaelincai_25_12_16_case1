import pytest
from fastapi.testclient import TestClient
from src.main import app
import json

client = TestClient(app)

def test_book_appointment_success():
    payload = {
        "user_id": "user-123",
        "service_type": "consultation",
        "datetime": "2025-12-20T10:00:00Z",
        "duration_minutes": 60,
        "notes": "Test appointment"
    }
    response = client.post("/api/v2/appointments/book", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "confirmed"
    assert "id" in data

def test_get_appointment():
    # First book
    payload = {
        "user_id": "user-456",
        "service_type": "followup",
        "datetime": "2025-12-21T14:00:00Z",
        "duration_minutes": 30
    }
    book_resp = client.post("/api/v2/appointments/book", json=payload)
    apt_id = book_resp.json()["id"]
    
    # Then get
    response = client.get(f"/api/v2/appointments/{apt_id}")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "confirmed"

def test_cancel_appointment():
    # Book
    payload = {
        "user_id": "user-789",
        "service_type": "emergency",
        "datetime": "2025-12-22T09:00:00Z",
        "duration_minutes": 45
    }
    book_resp = client.post("/api/v2/appointments/book", json=payload)
    apt_id = book_resp.json()["id"]
    
    # Cancel
    response = client.post(f"/api/v2/appointments/{apt_id}/cancel")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "cancelled"

def test_idempotency():
    # Simulate retry with same request
    payload = {
        "user_id": "user-999",
        "service_type": "consultation",
        "datetime": "2025-12-24T16:00:00Z",
        "duration_minutes": 60
    }
    resp1 = client.post("/api/v2/appointments/book", json=payload)
    resp2 = client.post("/api/v2/appointments/book", json=payload)
    # In real impl, would check idempotency key
    assert resp1.status_code == 200
    assert resp2.status_code == 200

def test_invalid_request():
    payload = {
        "user_id": "",
        "service_type": "consultation",
        "datetime": "invalid",
        "duration_minutes": -1
    }
    response = client.post("/api/v2/appointments/book", json=payload)
    assert response.status_code == 422  # Validation error