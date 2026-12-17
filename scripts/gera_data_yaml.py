"""Cria dataset/<nome>.local.yaml com o caminho desta máquina,
sem mexer no dataset versionado."""
import sys
from pathlib import Path

import yaml

PADRAO = "dataset/exports/epi-v1"
pasta = Path(sys.argv[1] if len(sys.argv) > 1 else PADRAO)
pasta = pasta.resolve()
origem = pasta / "data.yaml"
if not origem.is_file():
    sys.exit(
        f"[ERRO] Não achei {origem}\n"
        "Exporte o dataset do Roboflow antes (Aula 4)."
    )
dados = yaml.safe_load(origem.read_text(encoding="utf-8"))
if not isinstance(dados, dict):
    sys.exit(f"[ERRO] {origem} está vazio ou incompleto.")
dados["path"] = pasta.as_posix()
SPLITS = {"train": "train", "val": "valid", "test": "test"}
for chave, split in SPLITS.items():
    if (pasta / split / "images").is_dir():
        dados[chave] = f"{split}/images"
    else:
        dados.pop(chave, None)
saida = pasta.parent.parent / f"{pasta.name}.local.yaml"
texto = yaml.safe_dump(dados, sort_keys=False, allow_unicode=True)
saida.write_text(texto, encoding="utf-8")
print(f"[OK] {saida}")
