"""Fumaça do ferramental (Req 36.6): pacote importável e profile Hypothesis ``ci``."""

from hypothesis import settings

import olist
from olist.perfis_hypothesis import MAX_EXAMPLES_MINIMO


def test_pacote_importavel() -> None:
    assert olist.__version__


def test_profile_ci_tem_ao_menos_100_exemplos() -> None:
    perfil = settings.get_profile("ci")
    assert perfil.max_examples >= MAX_EXAMPLES_MINIMO >= 100
