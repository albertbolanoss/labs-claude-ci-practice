from collections.abc import Callable, Sequence

import pytest

from labs_claude_ci_practice.estadisticas import (
    desviacion_estandar,
    maximo,
    media,
    mediana,
    minimo,
    moda,
    rango,
    varianza,
)


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([1, 2, 3], 2.0), ([5], 5.0), ([-1, 1], 0.0), ([1.5, 2.5], 2.0)],
)
def test_media(datos: Sequence[float], expected: float) -> None:
    assert media(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([3, 1, 2], 2.0), ([1, 2, 3, 4], 2.5), ([7], 7.0)],
)
def test_mediana(datos: Sequence[float], expected: float) -> None:
    assert mediana(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([1, 2, 2, 3], 2.0), ([4], 4.0), ([1, 1, 2, 2], 1.0)],
)
def test_moda(datos: Sequence[float], expected: float) -> None:
    assert moda(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([2, 4, 4, 4, 5, 5, 7, 9], 4.0), ([3], 0.0), ([1, 3], 1.0)],
)
def test_varianza(datos: Sequence[float], expected: float) -> None:
    assert varianza(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([2, 4, 4, 4, 5, 5, 7, 9], 2.0), ([3], 0.0), ([1, 3], 1.0)],
)
def test_desviacion_estandar(datos: Sequence[float], expected: float) -> None:
    assert desviacion_estandar(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([3, 1, 2], 1.0), ([-5, 0], -5.0), ([4], 4.0)],
)
def test_minimo(datos: Sequence[float], expected: float) -> None:
    assert minimo(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([3, 1, 2], 3.0), ([-5, -1], -1.0), ([4], 4.0)],
)
def test_maximo(datos: Sequence[float], expected: float) -> None:
    assert maximo(datos) == expected


@pytest.mark.parametrize(
    ("datos", "expected"),
    [([3, 1, 2], 2.0), ([-5, 5], 10.0), ([4], 0.0)],
)
def test_rango(datos: Sequence[float], expected: float) -> None:
    assert rango(datos) == expected


@pytest.mark.parametrize(
    "funcion",
    [media, mediana, moda, varianza, desviacion_estandar, minimo, maximo, rango],
)
def test_empty_raises_value_error(funcion: Callable[[Sequence[float]], float]) -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        funcion([])
