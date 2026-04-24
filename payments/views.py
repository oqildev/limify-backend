"""Payment views module.

NOTE: Old booking payment endpoints (intent/webhook/status) removed.
Subscription payments are now handled via courses app:
- POST /v1/subscriptions/{id}/checkout
- POST /v1/subscriptions/payments/freedompay/webhook
"""
