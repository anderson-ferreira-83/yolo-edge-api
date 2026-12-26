"""Gate de qualidade do modelo (mAP@0.5). Demonstração do mecanismo.

ATENÇÃO: o COCO128 usa as MESMAS 128 imagens em treino e validação. O valor de mAP daqui NÃO comprova
generalização: serve só para mostrar como um limiar bloqueia uma liberação (exit code 1).
Um gate real exige um holdout fixo, com imagens nunca usadas no treino (use --dataset).

Uso: python scripts/validate_model.py [--model models/yolov8n.pt] [--threshold 0.50] [--dataset caminho.yaml]
"""
import argparse
import sys
import tempfile
from pathlib import Path

LIMIAR_PADRAO = 0.50
# fora do repositório: no contêiner (root) os gráficos não ficam no projeto
SAIDA = str(Path(tempfile.gettempdir()) / "gate")


def argumentos():
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="models/yolov8n.pt")
    p.add_argument("--threshold", type=float, default=LIMIAR_PADRAO)
    p.add_argument("--dataset", default=None, help="YAML do holdout fixo (recomendado)")
    p.add_argument("--split", default="val", choices=["val", "test"], help="use test no gate real")
    return p.parse_args()


def main():
    args = argumentos()
    caminho = Path(args.model)
    if not caminho.exists():
        print(f"[ERRO] Modelo não encontrado: {caminho}")
        sys.exit(1)
    from ultralytics import YOLO

    modelo = YOLO(str(caminho))
    if args.dataset:
        print(f"[INFO] Validando com o holdout: {args.dataset}")
        metricas = modelo.val(data=args.dataset, split=args.split, verbose=False, project=SAIDA)
    else:
        print("[AVISO] COCO128 (demonstração): treino e validação são as mesmas imagens; o mAP não comprova qualidade.")
        metricas = modelo.val(data="coco128.yaml", split="val", verbose=False, project=SAIDA)
    map50 = float(metricas.box.map50)
    print(f"[INFO] mAP@0.5 = {map50:.4f}  |  Limiar: {args.threshold:.4f}")
    if map50 < args.threshold:
        print("[FALHA] mAP abaixo do limiar. Liberação bloqueada.")
        sys.exit(1)
    print("[OK] Gate aprovado.")


if __name__ == "__main__":
    main()
