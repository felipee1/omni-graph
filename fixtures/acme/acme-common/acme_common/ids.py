import itertools
import threading

ORDER_PREFIX = "ord_"
ORDER_DIGITS = 10

_counter = itertools.count(1)
_lock = threading.Lock()


def new_order_id() -> str:
    """Return a new order ID: the prefix and a zero-padded sequence of ORDER_DIGITS digits."""
    with _lock:
        number = next(_counter)
    return ORDER_PREFIX + str(number).zfill(ORDER_DIGITS - 1)


def is_order_id(value: str) -> bool:
    return value.startswith(ORDER_PREFIX) and value[len(ORDER_PREFIX):].isdigit()
