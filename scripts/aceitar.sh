#!/usr/bin/env bash
# Aceite do candidato no Raspberry Pi: /ready + teste do modelo real. Grava release/aceite.json.
# Rode depois de scripts/deploy.sh sha-xxxxxxx. Faça o commit de release/aceite.json antes de criar a tag vX.Y.Z.
# Uso: scripts/aceitar.sh [--sem-teste-real]
#   Antes, tire a foto do aceite: scripts/foto_teste.py --classe NOME (grava tests/assets/MANIFESTO.json).
#   --sem-teste-real: contingência (câmera com defeito). O aceite fica PARCIAL e o promover.sh não promove.
# shellcheck source=_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

ULTIMO="$(python3 scripts/historico.py ultimo || true)"
if [ -z "$ULTIMO" ]; then echo "[ERRO] Nada implantado. Rode scripts/deploy.sh sha-xxxxxxx antes."; exit 1; fi
TAG="$(json_campo "$ULTIMO" tag)"
if ! [[ "$TAG" =~ ^sha-[0-9a-f]{7,40}$ ]]; then echo "[ERRO] O que está no ar é '$TAG', não um candidato sha-...."; exit 1; fi
DIGEST="$(json_campo "$ULTIMO" digest)"; COMMIT="$(json_campo "$ULTIMO" commit)"; SHA="$(json_campo "$ULTIMO" model_sha256)"; VERSAO="$(json_campo "$ULTIMO" versao_ready)"
echo "[1/2] /ready"
python3 scripts/pronto.py "$READY_URL" "$VERSAO" "$COMMIT" "$SHA" || { echo "[ERRO] /ready não confere."; exit 1; }
echo "[OK] /ready confere."
HOLDOUT=""
if [ "${1:-}" = "--sem-teste-real" ]; then
  echo "[2/2] Teste do modelo real: PULADO (--sem-teste-real). O aceite fica PARCIAL: não promove versão estável."
  RESULTADO="parcial"; MOTIVO="sem teste do modelo real"
else
  echo "[2/2] Teste do modelo real (dentro da imagem)"
  set +e
  docker compose exec -T yolo-api python - < scripts/teste_modelo_real.py
  CODIGO=$?
  set -e
  if [ "$CODIGO" = 2 ]; then echo "[PENDENTE] Foto do aceite ausente. Tire a foto com: scripts/foto_teste.py --classe NOME"; exit 2; fi
  if [ "$CODIGO" != 0 ]; then echo "[ERRO] O teste do modelo real falhou."; exit 1; fi
  RESULTADO="ok"; MOTIVO="teste do modelo real aprovado"
  HOLDOUT="$(python3 -c 'import json; print(json.load(open("tests/assets/MANIFESTO.json"))["sha256"].strip().lower())')"
fi
python3 scripts/historico.py aceite tag="$TAG" digest="$DIGEST" commit="$COMMIT" versao_ready="$VERSAO" model_sha256="$SHA" \
  modelo="$(json_campo "$ULTIMO" modelo)" \
  dvc_commit="$(json_campo "$ULTIMO" dvc_commit)" dvc_md5="$(json_campo "$ULTIMO" dvc_md5)" holdout_sha256="$HOLDOUT" resultado="$RESULTADO" motivo="$MOTIVO"
if [ "$RESULTADO" = parcial ]; then
  echo "[PARCIAL] Aceite gravado em release/aceite.json SEM o teste do modelo real: o promover.sh vai recusá-lo."
else
  echo "[OK] Aceite gravado em release/aceite.json. Faça o commit dele e crie a tag vX.Y.Z."
fi
