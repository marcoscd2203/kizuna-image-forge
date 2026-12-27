from unittest.mock import patch
from puente.comfy import limitar_ropa_escena
from puente.escena import ALTERNATE_OUTFITS, ALTERNATE_RANDOM, ORIGINAL_OUTFITS, CUSTOM_OUTFIT


def test_trajes_guardados_mantienen_fuerza():
    chain = [('personaje', 1.0)]
    for choice in (None, '', *ORIGINAL_OUTFITS, *ALTERNATE_OUTFITS, ALTERNATE_RANDOM):
        assert limitar_ropa_escena(chain, {'personaje'}, None, choice) == chain


def test_otra_ropa_solo_limita_personaje():
    chain = [('personaje', 1.0), ('estilo', 1.0), ('baja', 0.3)]
    for choice in ('Pijama', CUSTOM_OUTFIT):
        assert limitar_ropa_escena(chain, {'personaje','baja'}, None, choice) == [
            ('personaje', 0.6), ('estilo', 1.0), ('baja', 0.3)]
    assert chain[0][1] == 1.0


def test_conserva_medicion_y_no_sube_fuerza():
    for medida in (0.16, 0.8):
        with patch('puente.comfy.fuerza_cambios', return_value=medida):
            for fuerza in (1.0, 0.12):
                assert limitar_ropa_escena([('x', fuerza)], {'x'}, None, 'Pijama') == [('x', min(medida, fuerza))]
