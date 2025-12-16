"""
Schema definitions for the v2 coupon service
"""

from marshmallow import Schema, fields, validates, ValidationError


class CouponCalculateSchema(Schema):
    original_price = fields.Float(required=True)
    discount_rate = fields.Float(required=True)

    @validates('original_price')
    def validate_original_price(self, value, **kwargs):
        if value < 0:
            raise ValidationError('original_price must be non-negative')

    @validates('discount_rate')
    def validate_discount_rate(self, value, **kwargs):
        # Discount rate must be in the interval (0, 1] to avoid ambiguous zero discounts
        # 0 > disallowed, 1 allowed (100% of price, i.e. no discount)
        if not (0 < value <= 1):
            raise ValidationError('discount_rate must be > 0 and <= 1')
