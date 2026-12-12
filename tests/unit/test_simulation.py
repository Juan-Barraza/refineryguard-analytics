import numpy as np

from app.optimization.safety_stock import lead_time_demand, prob_exceed
from app.simulation.engine import simulate

ONE = np.array([1.0])


def test_reglas_basicas():
    base = simulate(np.array([1, 1, 1.0]), 1, [], 1, 1, 60, ONE)
    assert base.shortage_months == 1 and abs(base.service - 2 / 3) < 1e-12
    assert simulate(np.array([0, 1, 1.0]), 1, [], 1, 1, 60, ONE).service == 0.5
    assert simulate(np.array([0, 1, 1.0]), 1, [], 1, 2, 60, ONE).service == 1.0   # SM=2 anticipa


def test_orden_abierta_no_es_stock():
    r = simulate(np.array([1, 0, 0.0]), 0, [(2, 3)], 1, 6, 30, ONE)
    assert r.shortage_months == 1 and r.orders == 0       # posición 3 > PP: no compra aunque falte


def test_demanda_cero_y_no_negativo():
    r = simulate(np.zeros(12), 2, [], 1, 2, 30, ONE)
    assert r.service is None and r.avg_stock == 2


def test_bloques_y_probabilidad():
    y = np.array([1, 0, 2, 0.0])
    assert list(lead_time_demand(y, 2)) == [1, 2, 2]
    assert prob_exceed(y, 2, 1) == 2 / 3
