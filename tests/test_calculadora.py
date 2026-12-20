import pytest

from labs_claude_ci_practice.calculadora import sumar


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [(2, 3, 5), (0, 0, 0), (-1, 1, 0), (-2, -3, -5)],
)
def test_sumar(a: int, b: int, expected: int) -> None:
    assert sumar(a, b) == expected
