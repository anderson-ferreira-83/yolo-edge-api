#!/usr/bin/env python3
"""Consulta /ready e confere versão, commit e hash do modelo. Saída 0 só se tudo bater.

Uso: pronto.py URL VERSAO COMMIT MODEL_SHA256
"""
import json
import sys
import urllib.error
import urllib.request


def main(url, versao, commit, sha):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            corpo, codigo = json.load(r), r.status
    except urllib.error.HTTPError as e:   # 503 também traz o JSON
        corpo, codigo = json.load(e), e.code
    except (urllib.error.URLError, OSError, ValueError):
        return 2
    ok = (codigo == 200 and corpo.get("ready") is True and corpo.get("versao") == versao
          and corpo.get("commit") == commit and corpo.get("model_sha256") == sha)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
