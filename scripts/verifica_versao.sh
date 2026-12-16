#!/usr/bin/env bash
# Confere que versão, commit, digest e modelo do que está no ar batem com o histórico.
# Saída 0 se tudo confere; 1 se alguma linha diverge.
# shellcheck source=_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

ULTIMO="$(python3 scripts/historico.py ultimo || true)"
if [ -z "$ULTIMO" ]; then echo "Histórico vazio: nada implantado por deploy.sh."; exit 1; fi
# aqui vale o modelo REGISTRADO, e não uma variável MODEL_NAME esquecida no terminal
MODEL_NAME="$(json_campo "$ULTIMO" modelo)"; [ -n "$MODEL_NAME" ] || MODEL_NAME="yolov8n.pt"
MODELO="models/$MODEL_NAME"
FALHA=0
linha() { printf '%-34s %-9s %s\n' "$1" "$2" "$3"; if [ "$2" != "OK" ]; then FALHA=1; fi; }
compara() {  # $1 descrição  $2 valor registrado  $3 valor atual  $4 texto a mostrar se conferir
  if [ "$2" = "$3" ]; then linha "$1" OK "${4:-$2}"; else linha "$1" DIVERGE "registrado=$2 atual=$3"; fi
}
DIGEST="$(json_campo "$ULTIMO" digest)"; TAG="$(json_campo "$ULTIMO" tag)"
SHA_REG="$(json_campo "$ULTIMO" model_sha256)"; COMMIT_REG="$(json_campo "$ULTIMO" commit)"; VERSAO_REG="$(json_campo "$ULTIMO" versao_ready)"
READY="$(curl -s "$READY_URL" || true)"

echo "Conjunto registrado: tag $TAG | digest $DIGEST"
compara "/ready.versao = histórico" "$VERSAO_REG" "$(json_campo "$READY" versao)"
compara "/ready.model_name = histórico" "$MODEL_NAME" "$(json_campo "$READY" model_name)"
compara "/ready.commit = histórico" "$COMMIT_REG" "$(json_campo "$READY" commit)" "${COMMIT_REG:0:12}"
compara "/ready.model_sha256 = histórico" "$SHA_REG" "$(json_campo "$READY" model_sha256)" "${SHA_REG:0:16}..."
compara "arquivo do modelo = histórico" "$SHA_REG" "$(sha256_modelo || true)" "${SHA_REG:0:16}..."
IMAGEM_ID="$(docker inspect yolo-api --format '{{.Image}}' 2>/dev/null || true)"
DIGESTS_EM_USO="$(docker image inspect "${IMAGEM_ID:-none}" --format '{{join .RepoDigests " "}}' 2>/dev/null || echo 'sem contêiner')"
if [[ "$DIGESTS_EM_USO" == *"$DIGEST"* ]]; then linha "contêiner em execução = digest" OK "$DIGEST"; else linha "contêiner em execução = digest" DIVERGE "$DIGESTS_EM_USO"; fi
if [[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  compara "tag $TAG no registro = digest" "$DIGEST" "$(resolve_digest "$TAG" || true)"
fi
if ls models/*.dvc >/dev/null 2>&1; then
  compara "ponteiro DVC (md5) = histórico" "$(json_campo "$ULTIMO" dvc_md5)" "$(dvc_md5_atual)"
fi
if [ "$FALHA" = 0 ]; then echo "[OK] Tudo confere."; else echo "[DIVERGE] Há linhas que não conferem."; fi
exit "$FALHA"
