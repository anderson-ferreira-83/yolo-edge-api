"""Gera comparativo visual BGR vs RGB para inspeção."""
from pathlib import Path

import cv2

img_path = sorted(Path("dataset/exports/epi-v1/valid/images").glob("*.jpg"))[0]
frame    = cv2.imread(str(img_path))
output   = Path("preprocessing/outputs")
output.mkdir(parents=True, exist_ok=True)

rgb_display = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)  # ordem RGB

# Salva os dois para comparação via SCP
cv2.imwrite(str(output / "e1_rgb_correto.jpg"), frame)
cv2.imwrite(str(output / "e1_canais_trocados.jpg"),
            rgb_display)  # gravada sem converter: cores trocadas

print("Imagens salvas em preprocessing/outputs/")
print("No PowerShell do computador, troque usuario e NOME_DO_PI e rode:")
print("scp usuario@NOME_DO_PI.local:~/pnaat_edge_ai/aula3/yolo-edge-api/preprocessing/outputs/*.jpg .")
