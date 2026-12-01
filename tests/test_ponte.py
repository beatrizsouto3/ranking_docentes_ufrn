import pandas as pd

from src.etl.docentes import build_id_to_siape
from src.etl.ponte import build_bridge


def test_codocencia_nao_multiplica_evidencia_e_cadastro_resolve_empate():
    evaluation = pd.DataFrame([
        ("10", "1", "2017", "1"), ("10", "2", "2017", "1"),
        ("20", "1", "2017", "1"),
        ("30", "3", "2017", "1"),
    ], columns=["id_docente", "id_turma", "ano", "periodo"])
    classes = pd.DataFrame([
        ("1", "100", "2017", "1"), ("1", "100", "2017", "1"),
        ("1", "200", "2017", "1"), ("2", "100", "2017", "1"),
        ("3", "300", "2017", "1"), ("3", "400", "2017", "1"),
    ], columns=["id_turma", "siape", "ano", "periodo"])
    cadastro = pd.DataFrame({"id_servidor": ["10", "20"], "siape": ["100", "200"]})

    bridge, pairs = build_bridge(evaluation, classes, cadastro)
    by_id = bridge.set_index("id_docente")
    assert by_id.loc["10", ["siape", "n_turmas_evidencia", "status_vinculo"]].tolist() == ["100", 2, "ambos"]
    assert by_id.loc["20", "status_vinculo"] == "cadastro_2019"
    assert by_id.loc["20", "siape"] == "200"
    assert by_id.loc["30", "status_vinculo"] == "empate"
    assert pd.isna(by_id.loc["30", "siape"])
    assert pairs.set_index(["id_docente", "siape"]).loc[("10", "100"), "n_turmas"] == 2


def test_conflito_entre_fontes_nao_gera_vinculo_para_consumidores():
    evaluation = pd.DataFrame([("10", "1", "2018", "2")],
                              columns=["id_docente", "id_turma", "ano", "periodo"])
    classes = pd.DataFrame([("1", "100", "2018", "2")],
                           columns=["id_turma", "siape", "ano", "periodo"])
    cadastro = pd.DataFrame({"id_servidor": ["10"], "siape": ["200"]})
    bridge, _ = build_bridge(evaluation, classes, cadastro)
    assert bridge.loc[0, "status_vinculo"] == "nao_resolvido"
    assert pd.isna(bridge.loc[0, "siape"])
    mapping, _ = build_id_to_siape(bridge)
    assert "10" not in mapping
