"""Testes de contrato da API: rodam sem PyTorch e sem os pesos, com um modelo de mentira.

O app/main.py importa model.py, que importa torch e ultralytics. Aqui esses módulos são trocados
por versões de mentira ANTES do import. Para usar o modelo real, defina MODELO_REAL=1 (não é o caso
dos testes de contrato; o teste do modelo real é scripts/teste_modelo_real.py).
"""
import os
import sys
import types
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))          # "app" vira pacote: from app.main import app
sys.path.insert(0, str(RAIZ / "app"))  # imports internos do main.py: from schemas import ...

SHA_FALSO = "f" * 64


class _Valor:
    def __init__(self, v):
        self._v = v

    def item(self):
        return self._v

    def tolist(self):
        return self._v


class _Caixa:
    def __init__(self, xyxy, cls, conf):
        self.xyxy = [_Valor(xyxy)]
        self.cls = [_Valor(cls)]
        self.conf = [_Valor(conf)]


class _Resultado:
    boxes = [_Caixa([114.9, 197.4, 1114.5, 711.9], 0, 0.84), _Caixa([748.5, 41.9, 1143.1, 713.0], 0, 0.82)]

    def plot(self):
        return np.zeros((8, 8, 3), dtype=np.uint8)


class YOLOFalso:
    names = {0: "person", 27: "tie"}

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, img, conf=0.25, verbose=False, **opcoes):
        return [_Resultado()]


if os.environ.get("MODELO_REAL") != "1":
    torch = types.ModuleType("torch")
    torch.load = lambda *a, **k: None
    sys.modules.setdefault("torch", torch)
    ultralytics = types.ModuleType("ultralytics")
    ultralytics.YOLO = YOLOFalso
    sys.modules.setdefault("ultralytics", ultralytics)


@pytest.fixture(autouse=True)
def modelo_de_mentira(monkeypatch):
    """Evita procurar /app/models/yolov8n.pt: load_model devolve o YOLO falso e o hash é fixo."""
    import app.main as m

    monkeypatch.setattr(m, "load_model", lambda nome: YOLOFalso())
    monkeypatch.setattr(m, "model_sha256", lambda nome: SHA_FALSO)
    monkeypatch.delenv("MODEL_SHA256", raising=False)
