#!/usr/bin/env python3
"""Registro das implantações em deploy/historico.jsonl: uma linha JSON por evento.

A linha é sempre gerada por json.dumps (nunca por echo), com a hora em RFC 3339 e fuso.

Uso:
  historico.py add acao=deploy tag=v1.0.0 digest=sha256:... commit=... model_sha256=... resultado=ok
  historico.py aceite digest=... commit=... versao_ready=... model_sha256=... resultado=ok
  historico.py ultimo      imprime o último conjunto saudável (deploy ou rollback com resultado ok)
  historico.py anterior    imprime o conjunto saudável anterior ao último, com imagem ou modelo (nome ou conteúdo) diferente
"""
import json
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
HISTORICO = RAIZ / "deploy" / "historico.jsonl"
ACEITE = RAIZ / "release" / "aceite.json"
CAMPOS = ("quando", "acao", "tag", "digest", "commit", "versao_ready", "modelo", "model_sha256", "dvc_commit", "dvc_md5",
          "holdout_sha256", "resultado", "motivo")


def agora():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def ler():
    if not HISTORICO.exists():
        return []
    return [json.loads(linha) for linha in HISTORICO.read_text(encoding="utf-8").splitlines() if linha.strip()]


def registro_de(args):
    reg = {k: "" for k in CAMPOS}
    reg["quando"] = agora()
    for par in args:
        chave, _, valor = par.partition("=")
        if chave not in CAMPOS:
            sys.exit(f"campo desconhecido: {chave}")
        reg[chave] = valor
    if not reg["acao"] or not reg["resultado"]:
        sys.exit("informe acao= e resultado=")
    return reg


def gravar(reg):
    HISTORICO.parent.mkdir(parents=True, exist_ok=True)
    with HISTORICO.open("a", encoding="utf-8") as f:
        f.write(json.dumps(reg, ensure_ascii=False) + "\n")


def saudaveis():
    return [r for r in ler() if r["acao"] in ("deploy", "rollback") and r["resultado"] == "ok"]


def conjunto(r):
    """O que define a versão implantada: imagem, nome do modelo e conteúdo do modelo."""
    return (r["digest"], r.get("modelo", ""), r["model_sha256"])


def main(argv):
    if not argv:
        sys.exit(__doc__)
    cmd, args = argv[0], argv[1:]
    if cmd == "add":
        gravar(registro_de(args))
    elif cmd == "aceite":
        reg = registro_de(["acao=aceite"] + args)
        gravar(reg)
        ACEITE.parent.mkdir(parents=True, exist_ok=True)
        ACEITE.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif cmd == "ultimo":
        lista = saudaveis()
        if not lista:
            sys.exit(1)
        print(json.dumps(lista[-1], ensure_ascii=False))
    elif cmd == "anterior":
        lista = saudaveis()
        if not lista:
            sys.exit(1)
        atual = lista[-1]
        for reg in reversed(lista[:-1]):
            if conjunto(reg) != conjunto(atual):
                print(json.dumps(reg, ensure_ascii=False))
                return
        sys.exit(1)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
