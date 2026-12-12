from app.policy.reference import policy_from_rca, reference, rca_rule, suggested_quantity


def test_ejemplo_material_a_del_instructivo():
    # Sección 8: instalada 20, consumo 3 años 6, TE 180, horizonte 2
    pol = reference("A", False, 20, 6, 180, 2)
    assert pol.rca == 4 and pol.pp_theoretical == 2 and pol.pp == 2 and pol.sm == 8
    assert suggested_quantity(position=2, pp=pol.pp, sm=pol.sm) == 6     # 1 física + 1 en tránsito
    assert policy_from_rca(4, 180, 1).sm == 4                              # cobertura de un año


def test_ejemplo_seccion_5():
    assert suggested_quantity(position=3, pp=3, sm=8) == 5                 # compra 5, no 6
    assert suggested_quantity(position=4, pp=3, sm=8) == 0


def test_reglas_rca():
    assert rca_rule("A", True, 50, 0) == 5                                 # nuevo: 10 %
    assert rca_rule("B", False, 50, 0) == 10                               # A/B: piso 20 %
    assert rca_rule("C", False, 100, 30) == 10                             # C: consumo/3 si positivo
    assert rca_rule("C", False, 100, 0) == 20


def test_d_e_sin_politica():
    assert reference("D", False, 1, 0, 30, 1) is None
    assert reference("E", False, 1, 0, 30, 1) is None
