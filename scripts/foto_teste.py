#!/usr/bin/env python3
"""Foto do aceite: fotografa com a câmera do Raspberry Pi e grava tests/assets/MANIFESTO.json com o SHA-256 da foto.

Uso, na pasta do repositório, no Raspberry Pi:
  scripts/foto_teste.py --classe bottle                  fotografa e gera o manifesto
  scripts/foto_teste.py --classe bottle --sem-captura    usa a foto já colocada em tests/assets/foto_teste.jpg
A classe é o nome em inglês que o modelo usa (lista COCO: bottle, cup, book, chair...). Por privacidade,
a classe person não é aceita: fotografe só um objeto, sem pessoas, nem nos cantos da imagem.
Depois da foto, o script mostra uma PRÉVIA do que o modelo viu (consulta ao /predict da API local).
A prévia só informa: o aceite oficial é o scripts/aceitar.sh. A foto e o manifesto ficam só no Raspberry Pi:
o .gitignore os exclui do Git. O SHA-256 identifica os bytes da foto; não prova autoria nem autorização.
"""
import argparse
import base64
import getpass
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FOTO = RAIZ / "tests" / "assets" / "foto_teste.jpg"
MANIFESTO = RAIZ / "tests" / "assets" / "MANIFESTO.json"
READY_URL = os.getenv("READY_URL", "http://localhost:8000/ready")
PREDICT_URL = os.getenv("PREDICT_URL", READY_URL.rsplit("/", 1)[0] + "/predict")
CONF_PREVIA = 0.10   # limiar baixo só para a prévia: mostra até detecções fracas
FOLGA = 0.50         # meta de folga recomendada; o limite oficial é o do manifesto
PRIVACIDADE = ("[ERRO] Por privacidade, esta aula não aceita --classe person. Fotografe somente um objeto, sem "
               "pessoas, nem nos cantos da imagem. Sugestão: --classe bottle (garrafa lisa, inteira, fundo liso).")
COCO = ("person bicycle car motorcycle airplane bus train truck boat traffic_light fire_hydrant stop_sign "
        "parking_meter bench bird cat dog horse sheep cow elephant bear zebra giraffe backpack umbrella handbag tie "
        "suitcase frisbee skis snowboard sports_ball kite baseball_bat baseball_glove skateboard surfboard "
        "tennis_racket bottle wine_glass cup fork knife spoon bowl banana apple sandwich orange broccoli carrot "
        "hot_dog pizza donut cake chair couch potted_plant bed dining_table toilet tv laptop mouse remote keyboard "
        "cell_phone microwave oven toaster sink refrigerator book clock vase scissors teddy_bear hair_drier "
        "toothbrush")
COCO = tuple(c.replace("_", " ") for c in COCO.split())   # nomes do modelo; "_" aqui vira espaço
EM_PORTUGUES = {"copo": "cup", "caneca": "cup", "xicara": "cup", "xícara": "cup", "garrafa": "bottle",
                "cadeira": "chair", "livro": "book", "celular": "cell phone", "mochila": "backpack",
                "teclado": "keyboard", "tesoura": "scissors", "relogio": "clock", "relógio": "clock", "tigela": "bowl",
                "notebook": "laptop", "controle": "remote", "planta": "potted plant", "maca": "apple", "maçã": "apple"}


def roda(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def ignorado(caminho):
    return roda(["git", "check-ignore", "-q", str(caminho.relative_to(RAIZ))], cwd=RAIZ).returncode == 0


def api_rodando():
    r = roda(["docker", "ps", "--filter", "name=^yolo-api$", "--filter", "status=running", "-q"])
    return r.returncode == 0 and r.stdout.strip() != ""


def espera_ready(segundos=90):
    fim = time.time() + segundos
    while time.time() < fim:
        try:
            with urllib.request.urlopen(READY_URL, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(3)
    return False


API_NAO_VOLTOU = False


def fotografa():
    global API_NAO_VOLTOU
    if not shutil.which("rpicam-still"):
        sys.exit("[ERRO] rpicam-still não encontrado: rode este script no Raspberry Pi (a câmera da Aula 1).")
    parou = api_rodando()
    if parou:
        print("[1/3] Parando a yolo-api por alguns segundos, para liberar a câmera...")
        roda(["docker", "stop", "yolo-api"])
    try:
        print("[2/3] Fotografando (2 s para a câmera ajustar a luz)...")
        r = roda(["rpicam-still", "-n", "-t", "2000", "--width", "1280", "--height", "960", "-o", str(FOTO)],
                 timeout=60)
        if r.returncode != 0 or not FOTO.exists():
            print(r.stderr.strip()[-600:])
            sys.exit("[ERRO] A câmera não fotografou. Outro programa pode estar usando a câmera (feche o "
                     "rpicam-hello ou o stream) ou o cabo pode estar solto. Teste com: rpicam-hello --list-cameras")
    finally:
        if parou:
            print("[3/3] Subindo a yolo-api de novo e esperando o /ready...")
            roda(["docker", "start", "yolo-api"])
            if not espera_ready():
                API_NAO_VOLTOU = True


def previa(classe, minimo):
    """Mostra o que o modelo implantado vê na foto. Só informa: não muda o manifesto nem o aceite."""
    corpo = json.dumps({"image_base64": base64.b64encode(FOTO.read_bytes()).decode(), "confidence": CONF_PREVIA})
    req = urllib.request.Request(PREDICT_URL, data=corpo.encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            deteccoes = json.load(resp).get("detections", [])
    except Exception as erro:
        print(f"[AVISO] Prévia indisponível ({erro}). Isso não reprova a foto: rode o aceite oficial, "
              "scripts/aceitar.sh.")
        return
    melhor = {}
    for d in deteccoes:
        melhor[d["label"]] = max(melhor.get(d["label"], 0.0), float(d["confidence"]))
    top = sorted(melhor.items(), key=lambda kv: -kv[1])[:3]
    vistas = ", ".join(f"{k} {v:.2f}" for k, v in top) or "nenhuma"
    print(f"Prévia informativa (o aceite oficial ainda será feito por scripts/aceitar.sh). "
          f"Classes mais fortes: {vistas}.")
    c = melhor.get(classe)
    if c is None:
        print(f"[REFAÇA] '{classe}' não foi detectada acima de {CONF_PREVIA:.2f}: ajuste o enquadramento (câmera de "
              "pé, objeto inteiro com margem, fundo liso), melhore a luz ou troque o objeto, e fotografe de novo.")
    elif c < minimo:
        print(f"[REFAÇA] '{classe}' com confiança {c:.2f}, abaixo do mínimo do aceite ({minimo:.2f}): ajuste e "
              "fotografe de novo.")
    elif c < FOLGA:
        print(f"[ATENÇÃO] '{classe}' com confiança {c:.2f}: passa no mínimo ({minimo:.2f}), mas perto do limite. "
              f"Se puder, melhore o enquadramento até {FOLGA:.2f} ou mais.")
    else:
        print(f"[OK] '{classe}' com confiança {c:.2f}: boa folga sobre o mínimo do aceite ({minimo:.2f}).")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--classe", required=True, help="objeto que deve aparecer na foto, em inglês (ex.: cup)")
    p.add_argument("--sem-captura", action="store_true", help="não fotografa: usa tests/assets/foto_teste.jpg")
    a = p.parse_args()
    classe = a.classe.strip().lower()
    if classe in ("person", "pessoa", "pessoas"):
        sys.exit(PRIVACIDADE)
    if classe not in COCO:
        if classe in EM_PORTUGUES:
            sys.exit(f"[ERRO] Use o nome em inglês: --classe \"{EM_PORTUGUES[classe]}\" (e não '{a.classe}').")
        sys.exit(f"[ERRO] '{a.classe}' não é uma classe do modelo. Use o nome em inglês, por exemplo: "
                 "bottle, cup, chair, book, laptop.")
    os.chdir(RAIZ)
    FOTO.parent.mkdir(parents=True, exist_ok=True)
    for arquivo in (FOTO, MANIFESTO):
        if not ignorado(arquivo):
            sys.exit(f"[ERRO] O Git não ignora {arquivo.relative_to(RAIZ)}: ele iria para o repositório público. "
                     "O .gitignore da etapa 1 precisa ter tests/assets/foto_teste.jpg e tests/assets/MANIFESTO.json.")
    if a.sem_captura:
        if not FOTO.exists():
            sys.exit(f"[ERRO] Não achei {FOTO.relative_to(RAIZ)}.")
    else:
        fotografa()
    sha = hashlib.sha256(FOTO.read_bytes()).hexdigest()
    autor = roda(["git", "config", "user.name"]).stdout.strip() or getpass.getuser()
    agora = datetime.now().astimezone().isoformat(timespec="seconds")
    manifesto = {
        "arquivo": FOTO.name,
        "sha256": sha,
        "autor": autor,
        "licenca": "Foto feita pelo próprio aluno, só para o aceite da Aula 3. Fica no Raspberry Pi; não publicar.",
        "origem": f"câmera do Raspberry Pi {socket.gethostname()}, {agora}",
        "esperado": {"classe": classe, "minimo": 1, "confianca_minima": 0.3},
        "observacao": "O SHA-256 identifica os bytes desta foto; não prova autoria nem autorização de uso.",
    }
    MANIFESTO.write_text(json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Foto: {FOTO.relative_to(RAIZ)} ({FOTO.stat().st_size // 1024} KB)")
    print(f"[OK] SHA-256: {sha}")
    print(f"[OK] Manifesto gravado: {MANIFESTO.relative_to(RAIZ)} (classe esperada: {classe})")
    if API_NAO_VOLTOU:
        sys.exit(f"[ERRO] A foto e o manifesto foram gravados, mas a yolo-api não voltou (o /ready não respondeu "
                 f"200 em 90 s). Confira: docker ps -a; docker logs yolo-api; curl -s {READY_URL}")
    esperado = manifesto["esperado"]
    previa(esperado["classe"], float(esperado["confianca_minima"]))
    print("Próximo passo: scripts/aceitar.sh    |    No fim da aula: rm tests/assets/foto_teste.jpg "
          "tests/assets/MANIFESTO.json")


if __name__ == "__main__":
    main()
