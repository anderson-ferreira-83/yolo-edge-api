"""Testes unitários e de contrato da API (modelo de mentira, sem PyTorch e sem pesos).

Cobrem rotas, códigos HTTP, validação, decodificação e o formato das respostas.
Não testam o modelo: isso é papel de scripts/teste_modelo_real.py.
"""
import base64
import io
import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import _decode_image, app
from tests.conftest import SHA_FALSO

client = TestClient(app)


def _imagem_b64(largura=64, altura=48, formato="JPEG"):
    """Imagem simples gerada em código (sem arquivo e sem questão de licença)."""
    img = Image.new("RGB", (largura, altura), color=(128, 64, 192))
    buf = io.BytesIO()
    img.save(buf, format=formato)
    return base64.b64encode(buf.getvalue()).decode()


# ── Smoke: o serviço responde? ─────────────────────────────────

class TestSmoke:
    def test_health_status_200(self):
        """/health é a sonda de vida: HTTP 200 com status ok."""
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_health_payload_structure(self):
        data = client.get("/health").json()
        assert "status" in data
        assert "model_loaded" in data
        assert "model_name" in data

    def test_metrics_endpoint_accessible(self):
        assert client.get("/metrics").status_code == 200


# ── Unitários: funções isoladas ────────────────────────────────

class TestDecodeImage:
    def test_returns_numpy_array(self):
        assert isinstance(_decode_image(_imagem_b64()), np.ndarray)

    def test_correct_shape(self):
        assert _decode_image(_imagem_b64(64, 48)).shape == (48, 64, 3)

    def test_png_format(self):
        assert _decode_image(_imagem_b64(formato="PNG")).shape[2] == 3

    def test_invalid_base64_raises(self):
        with pytest.raises(Exception):
            _decode_image("dado_invalido_nao_e_base64")


# ── Contrato: /predict ─────────────────────────────────────────

class TestPredictEndpoint:
    @pytest.fixture
    def imagem_b64(self):
        return _imagem_b64()

    def test_predict_returns_200(self, imagem_b64):
        resp = client.post("/predict", json={"image_base64": imagem_b64, "confidence": 0.3})
        assert resp.status_code == 200

    def test_predict_detects_at_least_one_object(self, imagem_b64):
        data = client.post("/predict", json={"image_base64": imagem_b64, "confidence": 0.3}).json()
        assert len(data["detections"]) >= 1

    def test_predict_response_schema(self, imagem_b64):
        data = client.post("/predict", json={"image_base64": imagem_b64, "confidence": 0.3}).json()
        for campo in ("detections", "inference_ms", "model_used", "image_width", "image_height"):
            assert campo in data
        assert data["inference_ms"] >= 0

    def test_predict_detection_fields(self, imagem_b64):
        data = client.post("/predict", json={"image_base64": imagem_b64, "confidence": 0.3}).json()
        for det in data["detections"]:
            assert isinstance(det["label"], str)
            assert 0.0 <= det["confidence"] <= 1.0
            assert len(det["bbox"]) == 4

    def test_predict_missing_input_returns_422(self):
        """Requisição sem imagem deve retornar HTTP 422."""
        resp = client.post("/predict", json={"confidence": 0.3})
        assert resp.status_code == 422


# ── Contrato: /predict/batch ───────────────────────────────────

class TestBatchEndpoint:
    @pytest.fixture
    def duas_imagens_b64(self):
        b64 = _imagem_b64()
        return [b64, b64]

    def test_batch_returns_correct_count(self, duas_imagens_b64):
        data = client.post("/predict/batch", json={"images_base64": duas_imagens_b64, "confidence": 0.3}).json()
        assert len(data["results"]) == 2

    def test_batch_total_ms_is_not_negative(self, duas_imagens_b64):
        data = client.post("/predict/batch", json={"images_base64": duas_imagens_b64, "confidence": 0.3}).json()
        assert data["total_inference_ms"] >= 0


# ── Contrato: /ready (prontidão) ───────────────────────────────

class TestReady:
    def test_ready_200_quando_tudo_certo(self):
        resp = client.get("/ready")
        assert resp.status_code == 200
        data = resp.json()
        assert data["ready"] is True
        assert data["model_loaded"] is True
        assert data["model_sha256"] == SHA_FALSO

    def test_ready_informa_versao_e_commit(self):
        data = client.get("/ready").json()
        assert "versao" in data
        assert "commit" in data

    def test_ready_503_quando_modelo_nao_carrega(self, monkeypatch):
        import app.main as m

        def falha(nome):
            raise FileNotFoundError("sem pesos")

        monkeypatch.setattr(m, "load_model", falha)
        resp = client.get("/ready")
        assert resp.status_code == 503
        assert resp.json()["model_loaded"] is False

    def test_ready_503_quando_hash_diverge(self, monkeypatch):
        monkeypatch.setenv("MODEL_SHA256", "0" * 64)
        resp = client.get("/ready")
        assert resp.status_code == 503
        assert resp.json()["ready"] is False


# ── Logs estruturados ──────────────────────────────────────────

class TestLogs:
    def test_predict_emite_evento_json(self, capsys):
        client.post("/predict", json={"image_base64": _imagem_b64(), "confidence": 0.3})
        linhas = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("{")]
        eventos = [json.loads(ln) for ln in linhas]
        concluido = [e for e in eventos if e["event"] == "predict_complete"]
        assert concluido, "nenhum evento predict_complete"
        assert {"timestamp", "level", "event", "inference_ms"} <= set(concluido[0])
