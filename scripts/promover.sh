#!/usr/bin/env bash
# Promove o candidato aceito a versão estável, SEM reconstruir: a tag vX.Y.Z passa a apontar para o MESMO digest.
# O workflow roda este script quando você cria a tag. Recusa a promoção se algo não conferir.
# Uso: scripts/promover.sh vX.Y.Z      (variáveis: IMAGE_BASE, opcional para testes locais)
set -euo pipefail
TAG="${1:?uso: scripts/promover.sh vX.Y.Z}"
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
falha() { echo "[RECUSADO] $*"; exit 1; }

[[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || falha "a tag '$TAG' não tem o formato vX.Y.Z."
[ -f release/aceite.json ] || falha "release/aceite.json não existe: o candidato não tem aceite registrado."
campo() { python3 -c 'import json,sys; print(json.load(open("release/aceite.json")).get(sys.argv[1], ""))' "$1"; }
[ "$(campo resultado)" != parcial ] || falha "o aceite é parcial (sem o teste do modelo real). Tire a foto (scripts/foto_teste.py --classe NOME), rode scripts/aceitar.sh de novo e faça o commit do novo aceite."
[ "$(campo acao)" = aceite ] && [ "$(campo resultado)" = ok ] || falha "o aceite não está com resultado ok."
[[ "$(campo holdout_sha256)" =~ ^[0-9a-f]{64}$ ]] || falha "o aceite não informa o SHA-256 da foto do teste (holdout_sha256): o teste do modelo real não rodou."
DIGEST="$(campo digest)"; COMMIT="$(campo commit)"
[ -n "$DIGEST" ] && [ -n "$COMMIT" ] || falha "o aceite não informa digest e commit."
[ -n "$(campo model_sha256)" ] || falha "o aceite não informa o SHA-256 do modelo."

git cat-file -e "$COMMIT^{commit}" 2>/dev/null || falha "o commit aceito ($COMMIT) não existe neste repositório."
[ "v$(git show "$COMMIT:VERSION" | tr -d '[:space:]')" = "$TAG" ] || falha "a tag $TAG não corresponde ao arquivo VERSION do commit aceito."
OUTROS="$(git diff --name-only "$COMMIT" HEAD | grep -v '^release/' || true)"
[ -z "$OUTROS" ] || falha "depois do commit aceito mudaram arquivos além de release/: $OUTROS"

if [ -n "${IMAGE_BASE:-}" ]; then BASE="$IMAGE_BASE"; else BASE="ghcr.io/$(echo "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY ou IMAGE_BASE}" | tr '[:upper:]' '[:lower:]')"; fi
CAND="$BASE:sha-${COMMIT:0:7}"
ATUAL="$(docker buildx imagetools inspect "$CAND" --format '{{.Manifest.Digest}}')"
[ "$ATUAL" = "$DIGEST" ] || falha "o candidato $CAND está em $ATUAL, mas o aceite foi dado a $DIGEST."

echo "[OK] aceite confere: $TAG -> $DIGEST (commit $COMMIT)"
docker buildx imagetools create -t "$BASE:$TAG" "$BASE@$DIGEST"
NOVO="$(docker buildx imagetools inspect "$BASE:$TAG" --format '{{.Manifest.Digest}}')"
[ "$NOVO" = "$DIGEST" ] || falha "a tag $TAG ficou em $NOVO, diferente de $DIGEST."
echo "[PROMOVIDO] $BASE:$TAG -> $DIGEST (mesmo digest, sem reconstruir)"
