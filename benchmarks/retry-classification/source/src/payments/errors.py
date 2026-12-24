class GatewayError(Exception):
    """Base class for payment gateway errors."""


class TransientError(GatewayError):
    """A temporary problem. The same request may succeed later."""


class GatewayTimeoutError(TransientError):
    pass


class CardDeclinedError(GatewayError):
    """The bank refused the payment. Trying again will not help."""
