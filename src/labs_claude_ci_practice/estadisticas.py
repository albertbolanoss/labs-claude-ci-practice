"""Descriptive statistics over sequences of numbers."""

import statistics
from collections.abc import Sequence


def _validar(datos: Sequence[float]) -> None:
    """Raise ``ValueError`` if ``datos`` is empty."""
    if len(datos) == 0:
        raise ValueError("datos must not be empty")


def media(datos: Sequence[float]) -> float:
    """Return the arithmetic mean of ``datos``."""
    _validar(datos)
    return statistics.fmean(datos)


def mediana(datos: Sequence[float]) -> float:
    """Return the median of ``datos``."""
    _validar(datos)
    return float(statistics.median(datos))


def moda(datos: Sequence[float]) -> float:
    """Return the most common value of ``datos`` (the first one found on ties)."""
    _validar(datos)
    return float(statistics.mode(datos))


def varianza(datos: Sequence[float]) -> float:
    """Return the population variance of ``datos``."""
    _validar(datos)
    return float(statistics.pvariance(datos))


def desviacion_estandar(datos: Sequence[float]) -> float:
    """Return the population standard deviation of ``datos``."""
    _validar(datos)
    return float(statistics.pstdev(datos))


def minimo(datos: Sequence[float]) -> float:
    """Return the smallest value of ``datos``."""
    _validar(datos)
    return float(min(datos))


def maximo(datos: Sequence[float]) -> float:
    """Return the largest value of ``datos``."""
    _validar(datos)
    return float(max(datos))


def rango(datos: Sequence[float]) -> float:
    """Return the difference between the largest and smallest value of ``datos``."""
    return maximo(datos) - minimo(datos)
