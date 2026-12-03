def available(sku: str) -> int:
    return {"BOOK-01": 4}.get(sku, 0)
