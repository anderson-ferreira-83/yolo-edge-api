#!/usr/bin/env bash
# Volta ao conjunto saudável ANTERIOR do histórico: imagem (por digest) e modelo.
# Uso: scripts/rollback.sh [motivo]
# shellcheck source=_comum.sh
source "$(dirname "${BASH_SOURCE[0]}")/_comum.sh"

ANTERIOR="$(python3 scripts/historico.py anterior || true)"
if [ -z "$ANTERIOR" ]; then
  echo "[AVISO] Não há conjunto anterior no histórico. Nada a reverter."
  exit 1
fi
echo "[ROLLBACK] Voltando para $(json_campo "$ANTERIOR" tag) ($(json_campo "$ANTERIOR" digest))"
if ativa_conjunto "$ANTERIOR" rollback "${1:-manual}"; then
  echo "[OK] Conjunto anterior restaurado."
else
  echo "[ESTADO DESCONHECIDO] A reversão falhou. Confira com scripts/verifica_versao.sh."
  exit 3
fi
