from shop.orders import can_fulfill


def status() -> bool:
    return can_fulfill("BOOK-01", 2)
