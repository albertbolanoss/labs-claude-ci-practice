"""Basic arithmetic helpers."""


def sumar(a: int, b: int) -> int:
    """Return the sum of ``a`` and ``b``."""
    return a + b


def restar(a: int, b: int) -> int:
    """Return the difference of ``a`` and ``b``."""
    return a - b


def multiplicar(a: int, b: int) -> int:
    """Return the product of ``a`` and ``b``."""
    return a * b


def dividir(a: int, b: int) -> float:
    """Return ``a`` divided by ``b``, raising ``ZeroDivisionError`` if ``b`` is 0."""
    if b == 0:
        raise ZeroDivisionError("b must not be 0")
    return a / b
