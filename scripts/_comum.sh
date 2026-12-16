#!/usr/bin/env bash
# Funções comuns de implantação. Não execute este arquivo: ele é lido por deploy.sh, rollback.sh etc.
set -euo pipefail
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
READY_URL="${READY_URL:-http://localhost:8000/ready}"
TENTATIVAS="${TENTATIVAS:-12}"
ESPERA="${ESPERA:-5}"

# ghcr.io/<dono>/<repositório>, em minúsculas, a partir do remote origin (ou de IMAGE_BASE)
imagem_base() {
  if [ -n "${IMAGE_BASE:-}" ]; then echo "$IMAGE_BASE"; return; fi
  local url caminho
  url="$(git remote get-url origin)"
  caminho="${url#*github.com[:/]}"
  caminho="${caminho%.git}"
  echo "ghcr.io/$(echo "$caminho" | tr '[:upper:]' '[:lower:]')"
}

# digest do registro para uma tag (fonte independente de conferência)
resolve_digest() { docker buildx imagetools inspect "$(imagem_base):$1" --format '{{.Manifest.Digest}}'; }
rotulo() { docker image inspect "$1" --format "{{index .Config.Labels \"$2\"}}"; }
sha256_modelo() {
  [ -f "$MODELO" ] || { echo "[ERRO] modelo não encontrado: $MODELO (rode dvc pull)." >&2; return 1; }
  sha256sum "$MODELO" | cut -d' ' -f1
}
json_campo() { python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get(sys.argv[2], ""))' "$1" "$2"; }

# Modelo em uso: a variável MODEL_NAME, senão o do último conjunto saudável do histórico, senão yolov8n.pt.
# O nome do modelo faz parte do conjunto: o rollback volta também ao modelo anterior.
if [ -z "${MODEL_NAME:-}" ]; then
  MODEL_NAME="yolov8n.pt"
  _ULT="$(python3 scripts/historico.py ultimo 2>/dev/null || true)"
  if [ -n "$_ULT" ]; then
    MODEL_NAME="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1]).get("modelo") or "yolov8n.pt")' "$_ULT")"
  fi
fi
MODELO="models/$MODEL_NAME"
# commit cujo ponteiro .dvc é IGUAL ao que está no disco (depois de um rollback, não é o commit mais recente)
dvc_commit_atual() {
  local ptr c
  ptr="models/$MODEL_NAME.dvc"
  [ -e "$ptr" ] || return 0
  for c in $(git log --format=%H -- "$ptr" 2>/dev/null); do
    if git show "$c:$ptr" 2>/dev/null | cmp -s - "$ptr"; then echo "$c"; return 0; fi
  done
}
dvc_md5_atual() { grep -h -m1 'md5:' "models/$MODEL_NAME.dvc" 2>/dev/null | sed 's/.*md5: *//' || true; }

escreve_env() {  # $1 = imagem@digest, $2 = sha256 do modelo, $3 = nome do modelo
  printf 'YOLO_IMAGE=%s\nMODEL_SHA256=%s\nMODEL_NAME=%s\n' "$1" "$2" "$3" > "$RAIZ/.env"
}

espera_pronto() {  # $1 versão, $2 commit, $3 sha256 do modelo
  local i
  for i in $(seq 1 "$TENTATIVAS"); do
    if python3 scripts/pronto.py "$READY_URL" "$1" "$2" "$3"; then return 0; fi
    echo "  tentativa $i/$TENTATIVAS: /ready ainda não confere; aguardando ${ESPERA}s..."
    sleep "$ESPERA"
  done
  return 1
}

# Restaura o modelo exato de um conjunto: ponteiro .dvc daquele commit, dvc pull (se o cache não tiver) e conferência do SHA-256
restaura_modelo() {  # $1 = commit do ponteiro .dvc, $2 = sha256 esperado, $3 = nome do modelo
  local dvc="$1" esperado="$2" nome="$3" ptr atual
  ptr="models/$nome.dvc"
  if [ -n "$dvc" ] && command -v dvc >/dev/null 2>&1 && git cat-file -e "$dvc:$ptr" 2>/dev/null; then
    git show "$dvc:$ptr" > "$ptr"
    dvc pull -f "models/$nome" || echo "[AVISO] dvc pull falhou; conferindo o arquivo que está no disco."
  fi
  [ -f "models/$nome" ] || { echo "[ERRO] modelo não encontrado: models/$nome (rode dvc pull)."; return 1; }
  atual="$(sha256sum "models/$nome" | cut -d' ' -f1)"
  if [ -n "$esperado" ] && [ "$atual" != "$esperado" ]; then
    echo "[ERRO] SHA-256 do modelo ($atual) difere do esperado ($esperado)."
    return 1
  fi
}

# Coloca no ar um conjunto (imagem por digest + modelo) e registra o resultado no histórico
ativa_conjunto() {  # $1 = registro JSON, $2 = acao (deploy|rollback), $3 = motivo
  local reg="$1" acao="$2" motivo="$3" digest sha dvc md5 tag base ref versao commit modelo resultado=falha
  digest="$(json_campo "$reg" digest)"; sha="$(json_campo "$reg" model_sha256)"
  dvc="$(json_campo "$reg" dvc_commit)"; tag="$(json_campo "$reg" tag)"; md5="$(json_campo "$reg" dvc_md5)"
  modelo="$(json_campo "$reg" modelo)"; [ -n "$modelo" ] || modelo="yolov8n.pt"
  base="$(imagem_base)"; ref="$base@$digest"
  if restaura_modelo "$dvc" "$sha" "$modelo" && docker pull "$ref" >/dev/null; then
    versao="$(rotulo "$ref" org.opencontainers.image.version || true)"
    commit="$(rotulo "$ref" org.opencontainers.image.revision || true)"
    escreve_env "$ref" "$sha" "$modelo"
    # o Compose dá prioridade à variável do shell sobre o .env: exporta os valores DESTE conjunto
    export YOLO_IMAGE="$ref" MODEL_SHA256="$sha" MODEL_NAME="$modelo"
    MODELO="models/$modelo"
    if docker compose up -d --build && espera_pronto "$versao" "$commit" "$sha"; then resultado=ok; fi
  fi
  python3 scripts/historico.py add acao="$acao" tag="$tag" digest="$digest" commit="${commit:-}" versao_ready="${versao:-}" \
    modelo="$modelo" model_sha256="$sha" dvc_commit="$dvc" dvc_md5="$md5" resultado="$resultado" motivo="$motivo"
  [ "$resultado" = ok ]
}
