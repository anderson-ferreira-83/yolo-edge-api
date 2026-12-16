#!/usr/bin/env bash
# Implanta uma versão no Raspberry Pi, pelo DIGEST da imagem, com o modelo exato.
# Uso: [MODEL_NAME=outro.pt] scripts/deploy.sh <vX.Y.Z | sha-xxxxxxx> [--demo]
#  - MODEL_NAME: nome do modelo em models/ (padrão: o do último conjunto saudável, ou yolov8n.pt).
#  - vX.Y.Z: versão estável (promovida pelo CI sem reconstruir);  sha-xxxxxxx: candidato do CI.
#  - Qualquer outra tag (por exemplo demo-falha) só entra com --demo e fica registrada como demonstração.
# Se o /ready não confirmar versão, commit e hash do modelo, volta sozinho ao conjunto anterior.
# shellcheck source=_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

REF="${1:?uso: scripts/deploy.sh <vX.Y.Z | sha-xxxxxxx> [--demo]}"
DEMO=false
if [ "${2:-}" = "--demo" ]; then DEMO=true; fi
if ! [[ "$REF" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ || "$REF" =~ ^sha-[0-9a-f]{7,40}$ ]] && [ "$DEMO" = false ]; then
  echo "[RECUSADO] '$REF' não é versão estável (vX.Y.Z) nem candidato (sha-...). Para uma demonstração, use --demo."
  exit 2
fi

echo "========================================"
echo " Deploy de $REF - $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"
ANTERIOR="$(python3 scripts/historico.py ultimo || true)"
BASE="$(imagem_base)"
DIGEST="$(resolve_digest "$REF")" || { echo "[ERRO] A tag $REF não existe no registro. Confira o nome (aba Actions, resumo do job build)."; exit 1; }
echo "[INFO] imagem $BASE:$REF -> $DIGEST"
SHA_MODELO="$(sha256_modelo)" || exit 1
echo "[INFO] modelo $MODELO -> sha256 $SHA_MODELO"
MOTIVO="implantação"; if [ "$DEMO" = true ]; then MOTIVO="demonstracao"; fi
REGISTRO="$(python3 -c 'import json,sys; print(json.dumps({"digest": sys.argv[1], "tag": sys.argv[2], "model_sha256": sys.argv[3], "dvc_commit": sys.argv[4], "dvc_md5": sys.argv[5], "modelo": sys.argv[6]}))' \
  "$DIGEST" "$REF" "$SHA_MODELO" "$(dvc_commit_atual)" "$(dvc_md5_atual)" "$MODEL_NAME")"

echo "[1/2] Baixando e iniciando..."
if ativa_conjunto "$REGISTRO" deploy "$MOTIVO"; then
  echo "[OK] Deploy bem-sucedido: $REF ($DIGEST)"
  exit 0
fi

echo "[ERRO] O /ready não confirmou a versão. Revertendo..."
if [ -n "$ANTERIOR" ]; then
  if ativa_conjunto "$ANTERIOR" rollback "falha do deploy de $REF"; then
    echo "[ROLLBACK] Concluído: conjunto anterior restaurado (imagem e modelo)."
    exit 1
  fi
  echo "[ESTADO DESCONHECIDO] A reversão também falhou. Confira com scripts/verifica_versao.sh."
  exit 3
fi
echo "[AVISO] Não há conjunto anterior para reverter."
exit 1
