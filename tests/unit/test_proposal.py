import numpy as np

from app.policy.proposal import MaterialInput, propose


def mat(**kw):
    base = dict(cls="B", new=False, installed=15, lead_days=119, years=1, consumed36=11, demand36=18)
    base.update(kw)
    return MaterialInput(**base)


def test_m1_mat_035():
    p = propose(mat(), ("M1",))
    assert (p.ref_pp, p.ref_sm) == (2, 4)
    assert round(p.rca, 6) == 6.0 and p.pp == 2 and p.sm == 6
    assert "M1_RCA_DEMANDA" in p.reasons


def test_m1_mat_013():
    p = propose(mat(cls="A", installed=20, lead_days=132, consumed36=20, demand36=24), ("M1",))
    assert (p.ref_pp, p.ref_sm) == (3, 7) and (p.pp, p.sm) == (3, 8)


def test_ab_nunca_baja_proteccion():
    # Aunque la demanda sea menor que el consumo (no debería), A/B conserva la referencia
    p = propose(mat(demand36=0, lead_factor=0.5), ("M1", "M2", "M5"))
    assert p.pp >= p.ref_pp and p.sm >= p.ref_sm


def test_m2_y_m5_suben_pp():
    p2 = propose(mat(lead_factor=2.0), ("M2",))   # 3,67 × 238 / 360 = 2,4 → PP 3
    assert p2.pp > p2.ref_pp and "M2_PLAZO_REAL" in p2.reasons
    p5 = propose(mat(event_p90=3.0), ("M5",))
    assert p5.pp == 3 and "M5_TAMANO_PEDIDO" in p5.reasons


def test_m3_percentil():
    y = np.array([0, 2, 0, 0, 3, 0, 1, 0, 0, 2, 0, 0] * 4, float)
    p = propose(mat(cls="C", installed=10, consumed36=20, demand36=20, demand_dev=y, q=0.9), ("M3",))
    assert p.pp >= p.ref_pp and p.sm >= p.pp


def test_d_e_y_nuevos():
    assert propose(mat(cls="D")) is None
    p = propose(mat(cls="A", new=True, installed=50, lead_days=121, consumed36=0, demand36=0), ("M1", "M5"))
    assert (p.pp, p.sm) == (2, 5)      # MAT-018: sin historia, M1/M5 no aplican
