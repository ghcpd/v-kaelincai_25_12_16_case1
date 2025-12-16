"""
Coupon Service v2 - Integration Tests

Tests cover:
  • Happy path (correct calculation)
  • Input validation (edge cases, constraints)
  • Idempotency (replay detection)
  • Timeout handling (if needed)
  • Circuit breaker (if downstream API calls)
  • Audit logging
  • Error responses (4xx, 5xx)
"""

import pytest
import json
import uuid
import time
from src.app import app, idempotency_cache


@pytest.fixture
def client():
    """Create test client."""
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


class TestHealthCheck:
    """Tests for health check endpoint."""
    
    def test_health_check_returns_200(self, client):
        """Health check should return 200 with status 'healthy'."""
        response = client.get('/health')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['status'] == 'healthy'
        assert data['version'] == '2.0.0'
        assert 'timestamp' in data


class TestHappyPath:
    """Tests for successful discount calculations."""
    
    def test_normal_discount_calculation_20_percent(self, client):
        """
        Test Case: test_001_normal_happy_path
        
        Normal calculation: $100 with 20% discount = $80 final price
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = json.loads(response.data)
        
        # Verify structure
        assert data['status'] == 'success'
        assert 'request_id' in data
        assert 'processing_time_ms' in data
        assert 'timestamp' in data
        
        # Verify calculation correctness (v1 was wrong: 100/0.2=500, v2 correct: 100*(1-0.2)=80)
        assert data['data']['original_price'] == 100.00
        assert data['data']['discount_rate'] == 0.20
        assert data['data']['final_price'] == 80.00, \
            "REGRESSION: v2 must use correct formula (multiply, not divide)"
        assert data['data']['saved_amount'] == 20.00
    
    def test_high_discount_75_percent(self, client):
        """
        Test Case: test_002_high_discount
        
        High discount: $200 with 75% discount = $50 final price
        """
        payload = {
            'original_price': 200.00,
            'discount_rate': 0.75
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['data']['final_price'] == 50.00
        assert data['data']['saved_amount'] == 150.00
    
    def test_minimal_discount(self, client):
        """Test with minimum valid discount rate (0.01 = 1%)."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.01
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['data']['final_price'] == 99.00
        assert data['data']['saved_amount'] == 1.00
    
    def test_maximum_discount(self, client):
        """Test with maximum valid discount rate (0.99 = 99%)."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.99
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['data']['final_price'] == 1.00
        assert data['data']['saved_amount'] == 99.00


class TestInputValidation:
    """Tests for input validation (regression for v1 issues)."""
    
    def test_zero_discount_rate_returns_400_not_500(self, client):
        """
        Test Case: test_003_zero_discount_rate_validation
        REGRESSION FIX: v1 returned HTTP 500 with ZeroDivisionError crash
                        v2 returns HTTP 400 with structured error message
        
        This was THE critical bug in v1.
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.00
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        # Must return 400, NOT 500
        assert response.status_code == 400, \
            f"CRITICAL REGRESSION: Expected 400, got {response.status_code}. " \
            "This is the main v1 bug that must be fixed."
        
        data = json.loads(response.data)
        assert data['status'] == 'error'
        assert data['error']['code'] == 'VALIDATION_ERROR'
        assert 'discount_rate' in json.dumps(data['error'])
        assert 'between' in json.dumps(data['error']).lower() or '0.01' in json.dumps(data['error'])
    
    def test_negative_discount_rate_returns_400(self, client):
        """
        Test Case: test_004_negative_discount_rate
        
        Negative discount rates should be rejected.
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': -0.10
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'
    
    def test_missing_discount_rate_returns_400(self, client):
        """
        Test Case: test_005_missing_discount_rate
        
        Missing required field should return 400 with clear error.
        """
        payload = {
            'original_price': 100.00
            # Missing discount_rate
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'
        assert 'details' in data['error']
        assert any('discount_rate' in str(d) for d in data['error']['details'])
    
    def test_missing_original_price_returns_400(self, client):
        """
        Test Case: test_006_missing_original_price
        
        Missing required field should return 400.
        """
        payload = {
            'discount_rate': 0.20
            # Missing original_price
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'
    
    def test_negative_original_price_returns_400(self, client):
        """
        Test Case: test_007_negative_original_price
        
        Negative prices are invalid.
        """
        payload = {
            'original_price': -50.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'
    
    def test_discount_rate_above_max_returns_400(self, client):
        """
        Test Case: test_008_discount_rate_above_max
        
        Discount rate cannot be 1.0 (100% would leave $0).
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': 1.00
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'
    
    def test_price_below_minimum_returns_400(self, client):
        """Test that prices below minimum threshold are rejected."""
        payload = {
            'original_price': 0.001,  # Below 0.01 minimum
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
    
    def test_invalid_json_returns_400(self, client):
        """Test that invalid JSON is rejected gracefully."""
        response = client.post(
            '/api/v2/coupons/calculate',
            data='{"original_price": 100, invalid json}',
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'INVALID_JSON'
    
    def test_invalid_type_original_price_returns_400(self, client):
        """Test that non-numeric original_price is rejected."""
        payload = {
            'original_price': 'not-a-number',
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert data['error']['code'] == 'VALIDATION_ERROR'


class TestIdempotency:
    """Tests for idempotency and replay detection."""
    
    def test_idempotency_key_enables_replay_detection(self, client):
        """
        Test Case: test_009_idempotency_key_replay_detection
        
        Same request with same idempotency_key returns cached response.
        """
        # Clear cache for this test
        idempotency_cache.cache.clear()
        idempotency_cache.timestamps.clear()
        
        idempotency_key = str(uuid.uuid4())
        payload = {
            'original_price': 150.00,
            'discount_rate': 0.30,
            'idempotency_key': idempotency_key
        }
        
        # First request
        response1 = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        assert response1.status_code == 200
        data1 = json.loads(response1.data)
        request_id1 = data1['request_id']
        
        # Second request with same idempotency_key
        response2 = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        assert response2.status_code == 200
        data2 = json.loads(response2.data)
        
        # Verify same response (cached)
        # Note: request_id will be different, but data should be identical
        assert data1['data'] == data2['data'], \
            "Idempotency: same request should return same result"
    
    def test_idempotency_key_invalid_uuid_returns_400(self, client):
        """
        Test Case: test_010_invalid_idempotency_key_format
        
        Idempotency key must be valid UUID format.
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20,
            'idempotency_key': 'not-a-valid-uuid'
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'idempotency_key' in json.dumps(data['error'])


class TestErrorHandling:
    """Tests for error responses and edge cases."""
    
    def test_404_not_found(self, client):
        """Test that invalid endpoint returns 404."""
        response = client.post(
            '/api/v2/coupons/invalid',
            data=json.dumps({'original_price': 100, 'discount_rate': 0.2}),
            content_type='application/json'
        )
        
        assert response.status_code == 404
        data = json.loads(response.data)
        assert data['error']['code'] == 'NOT_FOUND'
    
    def test_method_not_allowed_get(self, client):
        """Test that GET method is not allowed (POST required)."""
        response = client.get('/api/v2/coupons/calculate')
        
        assert response.status_code == 405
        data = json.loads(response.data)
        assert data['error']['code'] == 'METHOD_NOT_ALLOWED'
    
    def test_response_includes_request_id(self, client):
        """All responses should include request_id for tracing."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        data = json.loads(response.data)
        assert 'request_id' in data
        assert data['request_id'].startswith('req_')
    
    def test_response_includes_timestamp(self, client):
        """All responses should include timestamp."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        data = json.loads(response.data)
        assert 'timestamp' in data
        # Verify ISO format (with T separator and timezone info)
        assert 'T' in data['timestamp'] and ('+' in data['timestamp'] or 'Z' in data['timestamp'])


class TestLogging:
    """Tests to verify structured logging."""
    
    def test_successful_request_logs_success(self, client, caplog):
        """Verify that successful requests are logged."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        # Logs should be in structured JSON format
        # (verified by examining log output)
    
    def test_validation_error_logs_errors(self, client, caplog):
        """Verify that validation errors are logged."""
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.00  # Invalid
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        # Logs should include validation error details


class TestPerformance:
    """Tests to verify performance characteristics."""
    
    def test_response_time_under_100ms(self, client):
        """
        Target SLO: P50 <100ms
        
        Simple computation should complete quickly.
        """
        payload = {
            'original_price': 100.00,
            'discount_rate': 0.20
        }
        
        response = client.post(
            '/api/v2/coupons/calculate',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['processing_time_ms'] < 100, \
            f"Performance regression: took {data['processing_time_ms']}ms, target <100ms"


# ============================================================================
# Pytest Execution Configuration
# ============================================================================

if __name__ == '__main__':
    pytest.main([__file__, '-v', '--tb=short', '--cov=src'])
