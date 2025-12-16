"""
Integration tests for v2 coupon service
"""

import json
import pytest
from src.app import app


@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


class TestCouponCalculate:
    def test_health_check(self, client):
        response = client.get('/health')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['status'] == 'ok'

    def test_normal_discount_calculation(self, client):
        # 100 * 0.8 = 80
        payload = {'original_price': 100, 'discount_rate': 0.8}
        response = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data['original_price'] == 100
        assert data['discount_rate'] == 0.8
        assert data['final_price'] == 80
        assert data['saved_amount'] == 20

    def test_zero_discount_rate_rejected(self, client):
        payload = {'original_price': 100, 'discount_rate': 0}
        response = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        assert response.status_code == 400
        data = json.loads(response.data)
        assert 'error' in data

    def test_negative_discount_rate_rejected(self, client):
        payload = {'original_price': 100, 'discount_rate': -0.1}
        response = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        assert response.status_code == 400

    def test_missing_parameters_rejected(self, client):
        payload = {'original_price': 100}
        response = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        assert response.status_code == 400

    def test_idempotent_response(self, client):
        payload = {'original_price': 200, 'discount_rate': 0.5}
        response1 = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        response2 = client.post('/api/coupons/calculate', data=json.dumps(payload), content_type='application/json')
        assert response1.status_code == 200
        assert response2.status_code == 200
        assert response1.data == response2.data
