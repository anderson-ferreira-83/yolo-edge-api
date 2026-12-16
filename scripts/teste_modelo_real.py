"""Teste do modelo real (slow): roda DENTRO da imagem, no Raspberry Pi.

Carrega os pesos, envia uma foto conhecida, executa a inferência e confere o esquema da resposta
e o nome do modelo. Uso: docker compose exec -T yolo-api python - < scripts/teste_modelo_real.py
Saída 0 = aprovado, 1 = reprovado, 2 = foto de teste ainda não fornecida.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

ASSETS = Path(os.getenv("ASSETS_DIR", "/app/assets"))
foto, manifesto = ASSETS / "foto_teste.jpg", ASSETS / "MANIFESTO.json"
if not foto.exists() or not manifesto.exists():
    print("[PENDENTE] foto_teste.jpg e MANIFESTO.json não estão em tests/assets (gere com scripts/foto_teste.py).")
    sys.exit(2)
dados = json.loads(manifesto.read_text(encoding="utf-8"))
sha = hashlib.sha256(foto.read_bytes()).hexdigest()
esperado_sha = dados["sha256"].strip().lower()   # aceita hash em maiúsculas (Get-FileHash)
if sha != esperado_sha:
    print(f"[FALHA] SHA-256 da foto ({sha}) difere do manifesto ({esperado_sha}).")
    sys.exit(1)

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, "/app")
import main  # noqa: E402

img = np.array(Image.open(foto).convert("RGB"))
modelo = main.get_default_model_name()
resp = main._run_inference(img, modelo, dados["esperado"].get("confianca_minima", 0.3))
classe, minimo = dados["esperado"]["classe"], dados["esperado"].get("minimo", 1)
achados = [d for d in resp.detections if d.label == classe]
problemas = []
if len(achados) < minimo:
    problemas.append(f"esperava ao menos {minimo} '{classe}', achou {len(achados)} (veja classes_vistas; "
                     "aproxime o objeto, melhore a luz e fotografe de novo)")
if resp.model_used != modelo:
    problemas.append(f"model_used={resp.model_used}, esperado {modelo}")
if resp.image_width != img.shape[1] or resp.image_height != img.shape[0]:
    problemas.append("dimensões da resposta não batem com a foto")
if resp.inference_ms <= 0:
    problemas.append("inference_ms não positivo")
print(json.dumps({"modelo": modelo, "model_sha256": main.model_sha256(modelo), "detections": len(resp.detections),
                  f"{classe}": len(achados), "classes_vistas": sorted({d.label for d in resp.detections}),
                  "inference_ms": resp.inference_ms}, ensure_ascii=False))
if problemas:
    print("[FALHA] " + "; ".join(problemas))
    sys.exit(1)
print("[OK] Teste do modelo real aprovado.")
