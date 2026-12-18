"""Confere se o modelo e o dataset falam das mesmas classes, com os mesmos IDs."""
import sys
from pathlib import Path

import yaml
from ultralytics import YOLO

sys.path.insert(0, ".")
from preprocessing.utils.evaluate import DATASET_YAML, MODEL_PATH


def por_id(nomes):
    """names do data.yaml (lista ou dicionário) como {id: nome}."""
    if isinstance(nomes, dict):
        return {int(k): str(v) for k, v in nomes.items()}
    return {i: str(v) for i, v in enumerate(nomes)}


with open(DATASET_YAML) as f:
    dados = yaml.safe_load(f)
nomes = por_id(dados["names"])
ids = set()
for rotulo in Path(dados["path"]).glob("*/labels/*.txt"):
    for linha in rotulo.read_text().splitlines():
        if linha.strip():
            ids.add(int(linha.split()[0]))
if not ids <= set(nomes):
    sys.exit(f"Rótulos com classe inválida: {sorted(ids - set(nomes))}")
print("Modelo:", MODEL_PATH)
if not MODEL_PATH.endswith("yolo-epi-base.pt"):
    print("OK, mas com o modelo genérico: as classes não foram comparadas e o mAP "
          "só exercita o método, sem conclusão sobre EPI.")
    sys.exit(0)
modelo = por_id(YOLO(MODEL_PATH).names)
if modelo != nomes:
    if {k: v.lower() for k, v in modelo.items()} == {k: v.lower() for k, v in nomes.items()}:
        sys.exit(f"Modelo {modelo} x dataset {nomes}: só a caixa difere. Exporte de novo:\n"
                 "  python scripts/roboflow_dataset.py exportar --projeto ID_DO_PROJETO "
                 "--versao N --refazer\n(o exportar grava os nomes em minúsculas).")
    sys.exit(f"Modelo {modelo} x dataset {nomes}: classes ou IDs diferentes. "
             "Chame o professor: este dataset não serve para o modelo da aula.")
print("OK: modelo e dataset têm as mesmas classes, com os mesmos IDs.")
