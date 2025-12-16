"""
V2 Coupon Service

A robust replacement for the legacy coupon service.
"""

from flask import Flask, request, jsonify
from uuid import uuid4
import logging
from .logging_utils import get_logger
from .schemas import CouponCalculateSchema

app = Flask(__name__)
logger = get_logger(__name__)

@app.route('/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok'})


@app.route('/api/coupons/calculate', methods=['POST'])
def calculate():
    # Assign a request id for traceability
    request_id = request.headers.get('X-Request-ID', str(uuid4()))
    logger.info('calculate_request', extra={'request_id': request_id, 'payload': request.json})

    schema = CouponCalculateSchema()
    try:
        data = schema.load(request.json or {})
    except Exception as err:
        # Validation error -> return structured 400
        logger.warning('validation_failure', extra={'request_id': request_id, 'error': str(err)})
        return jsonify({'error': str(err)}), 400

    original_price = data['original_price']
    discount_rate = data['discount_rate']

    # Correct semantics: discount_rate is a fraction (0-1) applied to the original_price
    final_price = original_price * discount_rate
    saved_amount = original_price - final_price

    response = {
        'original_price': original_price,
        'discount_rate': discount_rate,
        'final_price': final_price,
        'saved_amount': saved_amount,
    }

    logger.info('calculate_response', extra={'request_id': request_id, 'response': response})
    return jsonify(response)


if __name__ == '__main__':
    # Allow port override via env var for flexible testing/deployment
    import os
    port = int(os.getenv('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
