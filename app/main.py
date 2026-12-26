import base64
import io
import json
import os
import time
import uuid
import subprocess
import threading
import asyncio
from fastapi import FastAPI, HTTPException, Response, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
import tempfile
from PIL import Image
from preprocessing.preprocessor import CONFIG_DEFAULT, Preprocessor
import numpy as np
import httpx
import cv2

from schemas import (
    PredictRequest, PredictResponse,
    BatchPredictRequest, BatchPredictResponse,
    HealthResponse, MetricsResponse, Detection, ReadyResponse
)
from model import load_model, get_default_model_name, model_sha256

# Versão e commit chegam da imagem (ARG VERSAO e COMMIT no Dockerfile)
VERSAO = os.getenv("APP_VERSION", "dev")
COMMIT = os.getenv("APP_COMMIT", "desconhecido")

app = FastAPI(
    title="YOLO Inference API",
    description="API REST para inferência com YOLOv8 e Câmera no Raspberry Pi 5",
    version=VERSAO,
)

_metrics = {"total": 0, "success": 0, "total_ms": 0.0}


def log_event(event: str, level: str = "INFO", **campos):
    """Escreve um evento em JSON, uma linha por evento, no stdout (lido por docker compose logs)."""
    registro = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "level": level, "event": event, **campos}
    print(json.dumps(registro, ensure_ascii=False), flush=True)

_camera_lock = threading.Lock()  # a câmera atende um uso por vez

_preprocessor = Preprocessor(CONFIG_DEFAULT)   # instância global

def _decode_image(image_base64: str) -> np.ndarray:
    raw = base64.b64decode(image_base64)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    return np.array(img)

def _load_image_from_request(request: PredictRequest) -> np.ndarray:
    if not request.image_base64 and not request.image_url:
        raise HTTPException(status_code=422, detail="Forneça image_base64 ou image_url.")

    if request.image_base64:
        return _decode_image(request.image_base64)
    else:
        resp = httpx.get(request.image_url, timeout=15.0, follow_redirects=True)
        resp.raise_for_status()
        img = Image.open(io.BytesIO(resp.content)).convert("RGB")
        return np.array(img)

def _ler_camera(device_id: int) -> np.ndarray:
    """Captura frame via rpicam-still (Câmera CSI) ou OpenCV (Câmera USB)."""
    # 1. Tenta captura nativa CSI da Raspberry Pi (rpicam-still / libcamera-still)
    for cmd_tool in ["rpicam-still", "libcamera-still"]:
        try:
            cmd = [
                cmd_tool,
                "-t", "500",            # 500ms para ajuste de exposição e balanço de branco
                "-n",                   # Sem janela de preview
                "-o", "-",              # Saída direta em memória (stdout)
                "--width", "640",
                "--height", "480",
                "-e", "jpg"
            ]
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
            if result.returncode == 0 and len(result.stdout) > 0:
                img = Image.open(io.BytesIO(result.stdout)).convert("RGB")
                return np.array(img)
        except Exception:
            pass

    # 2. Fallback para Câmeras USB padrão (V4L2)
    cap = cv2.VideoCapture(device_id)
    if cap.isOpened():
        try:
            for _ in range(3):
                cap.read()
            ret, frame_bgr = cap.read()
            if ret and frame_bgr is not None:
                return cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        finally:
            cap.release()

    raise HTTPException(
        status_code=500,
        detail="Falha ao capturar imagem da câmera. Verifique a conexão do cabo flat."
    )

def _capture_frame_from_camera(device_id: int = 0) -> np.ndarray:
    """Tira uma foto, se a câmera estiver livre."""
    if not _camera_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="A câmera está em uso. Feche o vídeo ao vivo ou aguarde a outra foto.")
    try:
        return _ler_camera(device_id)
    finally:
        _camera_lock.release()

def _detectar(model, img_rgb: np.ndarray, confidence: float,
              imgsz: int = 640):
    """O Ultralytics espera BGR; o resto da API usa RGB."""
    img_bgr = np.ascontiguousarray(img_rgb[:, :, ::-1])
    return model(img_bgr, conf=confidence, imgsz=imgsz,
                 verbose=False)

def _anotada_rgb(result) -> np.ndarray:
    """plot() devolve a foto em BGR; volta para RGB antes de salvar."""
    return np.ascontiguousarray(result.plot()[:, :, ::-1])

def _run_inference(image_np: np.ndarray, model_name: str, confidence: float) -> PredictResponse:
    model = load_model(model_name)

    # Pré-processamento explícito
    # image_np chega em RGB (já convertido em _decode_image) --
    # o Preprocessor espera BGR, então converte temporariamente
    frame_bgr   = image_np[:, :, ::-1]
    preproc_res = _preprocessor.process(frame_bgr)
    frame_ready = preproc_res.frame  # RGB, letterboxed

    t0 = time.perf_counter()
    # _detectar converte para BGR, que é o que o modelo espera
    results = _detectar(model, frame_ready, confidence,
                        imgsz=_preprocessor.cfg.infer_size)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    detections = []
    for r in results:
        for box in r.boxes:
            # Ajusta as coordenadas do espaço letterboxed de volta ao
            # espaço da imagem original -- sem isso, os bboxes retornados
            # pela API ficam deslocados sempre que houver padding
            bbox_lb = np.array(box.xyxy[0].tolist())
            bbox_lb = bbox_lb.reshape(1, 4)
            bbox_orig = _preprocessor.adjust_boxes(bbox_lb, preproc_res)[0]
            cls_id = int(box.cls[0].item())
            conf_val = float(box.conf[0].item())

            detections.append(Detection(
                label=model.names[cls_id],
                confidence=round(conf_val, 4),
                bbox=[round(float(c), 2) for c in bbox_orig],
            ))

    h, w = image_np.shape[:2]
    return PredictResponse(
        detections=detections,
        inference_ms=round(elapsed_ms, 2),
        model_used=model_name,
        image_width=w,
        image_height=h,
    )

# ── Endpoints Originais ─────────────────────────────────────

@app.get("/health", response_model=HealthResponse)
async def health_check():
    model_name = get_default_model_name()
    try:
        load_model(model_name)
        loaded = True
    except Exception as erro:
        print(f"[health] o modelo não carregou: {erro}", flush=True)
        loaded = False
    return HealthResponse(status="ok", model_loaded=loaded, model_name=model_name)


@app.get("/ready", response_model=ReadyResponse)
def ready():
    """Prontidão: 200 só se o modelo carregou e o hash confere com o esperado; senão 503."""
    model_name = get_default_model_name()
    esperado = os.getenv("MODEL_SHA256", "")
    try:
        load_model(model_name)
        carregado = True
        sha = model_sha256(model_name)
    except Exception as erro:
        log_event("ready_error", level="WARN", reason=str(erro))
        carregado, sha = False, ""
    pronto = carregado and (not esperado or sha == esperado)
    corpo = ReadyResponse(ready=pronto, model_loaded=carregado, model_name=model_name, versao=VERSAO, commit=COMMIT, model_sha256=sha)
    return JSONResponse(status_code=200 if pronto else 503, content=corpo.model_dump())

@app.post("/predict", response_model=PredictResponse)
def predict(request: PredictRequest):
    _metrics["total"] += 1
    request_id = str(uuid.uuid4())[:8]
    log_event("predict_start", request_id=request_id, model=request.model_name, confidence=request.confidence)
    try:
        img = _load_image_from_request(request)
        result = _run_inference(img, request.model_name, request.confidence)
        _metrics["success"] += 1
        _metrics["total_ms"] += result.inference_ms
        log_event("predict_complete", request_id=request_id, model=result.model_used, detections=len(result.detections),
                  inference_ms=result.inference_ms, image_size=f"{result.image_width}x{result.image_height}")
        return result
    except HTTPException as e:
        log_event("predict_error", level="WARN", request_id=request_id, reason=str(e.detail))
        raise
    except FileNotFoundError as e:
        log_event("predict_error", level="ERROR", request_id=request_id, reason=str(e))
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        log_event("predict_error", level="ERROR", request_id=request_id, reason=str(e))
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/predict/image", responses={200: {"content": {"image/jpeg": {}}}})
def predict_image(request: PredictRequest):
    """Executa inferência em imagem enviada e retorna JPEG com caixas delimitadoras."""
    _metrics["total"] += 1
    try:
        img_rgb = _load_image_from_request(request)
        model = load_model(request.model_name)

        t0 = time.perf_counter()
        results = _detectar(model, img_rgb, request.confidence)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        _metrics["success"] += 1
        _metrics["total_ms"] += elapsed_ms

        annotated_array = _anotada_rgb(results[0])
        annotated_pil = Image.fromarray(annotated_array)

        buffer = io.BytesIO()
        annotated_pil.save(buffer, format="JPEG", quality=95)

        return Response(content=buffer.getvalue(), media_type="image/jpeg")
    except HTTPException:
        raise
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ── Novos Endpoints: Integração com a Câmera ────────────────

@app.post("/predict/camera", response_model=PredictResponse)
def predict_from_camera(
    device_id: int = Query(0, description="Índice do dispositivo (/dev/videoX)"),
    confidence: float = Query(0.25, ge=0.0, le=1.0, description="Limiar de confiança"),
    model_name: str = Query(get_default_model_name(), description="Modelo YOLO a ser utilizado")
):
    """Dispara a captura de uma foto pela câmera, infere e retorna as detecções em JSON."""
    _metrics["total"] += 1
    try:
        img_rgb = _capture_frame_from_camera(device_id=device_id)
        result = _run_inference(img_rgb, model_name, confidence)
        _metrics["success"] += 1
        _metrics["total_ms"] += result.inference_ms
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/predict/camera/image", responses={200: {"content": {"image/jpeg": {}}}})
def predict_from_camera_image(
    device_id: int = Query(0, description="Índice do dispositivo (/dev/videoX)"),
    confidence: float = Query(0.25, ge=0.0, le=1.0, description="Limiar de confiança"),
    model_name: str = Query(get_default_model_name(), description="Modelo YOLO a ser utilizado")
):
    """Dispara a câmera, infere e renderiza a foto real capturada com os bounding boxes na Swagger UI."""
    _metrics["total"] += 1
    try:
        img_rgb = _capture_frame_from_camera(device_id=device_id)
        model = load_model(model_name)

        t0 = time.perf_counter()
        results = _detectar(model, img_rgb, confidence)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        _metrics["success"] += 1
        _metrics["total_ms"] += elapsed_ms

        annotated_array = _anotada_rgb(results[0])
        annotated_pil = Image.fromarray(annotated_array)

        buffer = io.BytesIO()
        annotated_pil.save(buffer, format="JPEG", quality=95)

        return Response(content=buffer.getvalue(), media_type="image/jpeg")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ── Endpoints Batch e Métricas ──────────────────────────────

@app.post("/predict/batch", response_model=BatchPredictResponse)
def predict_batch(request: BatchPredictRequest):
    t_total = time.perf_counter()
    results = []
    for img_b64 in request.images_base64:
        img = _decode_image(img_b64)
        results.append(_run_inference(img, request.model_name, request.confidence))
    total_ms = (time.perf_counter() - t_total) * 1000
    return BatchPredictResponse(results=results, total_inference_ms=round(total_ms, 2))

@app.get("/metrics", response_model=MetricsResponse)
async def get_metrics():
    avg = (_metrics["total_ms"] / _metrics["success"] if _metrics["success"] > 0 else 0.0)
    return MetricsResponse(
        total_requests=_metrics["total"],
        successful_requests=_metrics["success"],
        avg_inference_ms=round(avg, 2),
    )


# ── Streaming de Vídeo (MJPEG) ──────────────────────────────

def _ler_quadros(saida, recente: dict, chegou: threading.Event):
    """Lê o vídeo sem parar e guarda só o quadro mais recente.

    A câmera envia mais quadros do que o modelo consegue analisar. Se todos
    esperassem a vez numa fila, o vídeo apareceria vários segundos atrasado.
    """
    buffer = b""
    while True:
        chunk = saida.read1(65536)
        if not chunk:                      # a câmera foi encerrada
            break
        buffer += chunk
        while True:
            start = buffer.find(b"\xff\xd8")
            end = buffer.find(b"\xff\xd9", start + 2) if start != -1 else -1
            if start == -1 or end == -1:
                break
            recente["jpeg"] = buffer[start:end + 2]   # substitui o anterior
            buffer = buffer[end + 2:]
            chegou.set()
    recente["jpeg"] = None
    chegou.set()


@app.get("/stream/camera")
async def stream_camera(
    request: Request,
    confidence: float = Query(0.25, ge=0.0, le=1.0, description="Limiar de confiança"),
    model_name: str = Query(get_default_model_name(), description="Modelo YOLO a ser utilizado"),
    framerate: int = Query(15, ge=1, le=30, description="FPS de captura solicitados ao sensor"),
):
    """Transmite vídeo contínuo da câmera com detecções YOLO sobrepostas em cada frame."""
    # Pega a trava antes de responder: assim dois pedidos não abrem a câmera juntos.
    if not _camera_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail="A câmera está em uso. Feche o outro vídeo ou aguarde a foto terminar.",
        )
    estado = {"proc": None, "encerrado": False}

    def encerrar_camera():
        """Para o rpicam-vid e libera a trava. Pode ser chamada mais de uma vez."""
        if estado["encerrado"]:
            return
        estado["encerrado"] = True
        proc = estado["proc"]
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)
        _camera_lock.release()

    try:
        model = load_model(model_name)
    except Exception:
        encerrar_camera()
        raise

    async def frame_generator():
        cmd = [
            "rpicam-vid",
            "-t", "0",                  # sem limite de tempo — roda até ser encerrado
            "-n",                       # sem janela de preview
            "--codec", "mjpeg",
            "--quality", "80",
            "--width", "640",
            "--height", "480",
            "--framerate", str(framerate),
            "-o", "-",                  # saída em stdout
        ]
        # As mensagens da câmera vão para um arquivo temporário: um PIPE que ninguém lê enche e trava o vídeo.
        mensagens = tempfile.TemporaryFile()
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=mensagens)
            estado["proc"] = proc
            print(f"[stream/camera] rpicam-vid iniciado (pid={proc.pid})", flush=True)
            loop = asyncio.get_event_loop()
            recente = {"jpeg": None}
            chegou = threading.Event()
            threading.Thread(target=_ler_quadros, args=(proc.stdout, recente, chegou), daemon=True).start()
            while True:
                if await request.is_disconnected():
                    break

                # Espera um quadro novo, por no máximo 5 s
                if not await loop.run_in_executor(None, chegou.wait, 5.0):
                    print("[stream/camera] Nenhum frame em 5s — encerrando (câmera pode estar ocupada ou não detectada).", flush=True)
                    break
                chegou.clear()
                # só o mais novo: os atrasados são descartados
                raw_frame = recente["jpeg"]
                if raw_frame is None:
                    break

                img = Image.open(io.BytesIO(raw_frame)).convert("RGB")
                results = _detectar(model, np.array(img), confidence)
                annotated_pil = Image.fromarray(_anotada_rgb(results[0]))

                out_buffer = io.BytesIO()
                annotated_pil.save(out_buffer, format="JPEG", quality=85)
                jpeg_bytes = out_buffer.getvalue()

                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpeg_bytes + b"\r\n"
                )
        finally:
            encerrar_camera()
            tamanho = mensagens.seek(0, 2)
            mensagens.seek(max(0, tamanho - 2000))
            ultimas = mensagens.read().decode(errors="ignore").strip()
            mensagens.close()
            if ultimas:
                print(f"[stream/camera] últimas mensagens do rpicam-vid:\n{ultimas}", flush=True)

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        background=BackgroundTask(encerrar_camera),
    )

@app.get("/stream/view", response_class=HTMLResponse)
async def stream_view():
    """Página simples para visualizar o stream anotado no navegador."""
    return """
    <!DOCTYPE html>
    <html>
    <head><title>YOLO Live Stream — Raspberry Pi 5</title></head>
    <body style="margin:0; background:#111; display:flex; justify-content:center; align-items:center; height:100vh;">
        <img src="/stream/camera" style="max-width:100%; height:auto;" />
    </body>
    </html>
    """
