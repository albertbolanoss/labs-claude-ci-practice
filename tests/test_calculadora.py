import pytest

from labs_claude_ci_practice.calculadora import dividir, multiplicar, restar, sumar


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(2, 3, 5), (0, 0, 0), (-1, 1, 0), (-2, -3, -5)],
)
def test_sumar(a: int, b: int, expected: int) -> None:
    assert sumar(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(5, 3, 2), (0, 0, 0), (1, -1, 2), (-2, -3, 1)],
)
def test_restar(a: int, b: int, expected: int) -> None:
    assert restar(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(2, 3, 6), (0, 5, 0), (-1, 4, -4), (-2, -3, 6)],
)
def test_multiplicar(a: int, b: int, expected: int) -> None:
    assert multiplicar(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(6, 3, 2.0), (1, 2, 0.5), (-4, 2, -2.0), (0, 5, 0.0)],
)
def test_dividir(a: int, b: int, expected: float) -> None:
    result = dividir(a, b)
    assert isinstance(result, float)
    assert result == expected


def test_dividir_by_zero() -> None:
    with pytest.raises(ZeroDivisionError):
        dividir(1, 0)
