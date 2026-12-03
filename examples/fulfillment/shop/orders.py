from .inventory import available


def can_fulfill(sku: str, quantity: int) -> bool:
    return quantity > 0 and available(sku) >= quantity
