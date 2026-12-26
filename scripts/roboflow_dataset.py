#!/usr/bin/env python3
"""
scripts/roboflow_dataset.py
Lista, envia e exporta o dataset do Roboflow sem escrever a chave no comando.

Uso:
  python scripts/roboflow_dataset.py listar
  python scripts/roboflow_dataset.py listar   --projeto ID_DO_PROJETO
  python scripts/roboflow_dataset.py enviar   --projeto ID_DO_PROJETO
  python scripts/roboflow_dataset.py exportar --projeto ID_DO_PROJETO --versao 1

A chave é pedida na hora e não aparece na tela.
"""
import argparse
import contextlib
import getpass
import io
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

CLASSES = {"capacete", "colete", "pessoa"}
IMAGENS = {".jpg", ".jpeg", ".png"}
ESPACO = None       # workspace do Roboflow, aberto em main()


class Falha(Exception):
    """Erro com mensagem pronta para o aluno."""


@contextlib.contextmanager
def etapa(descricao, dica=""):
    """Cala as mensagens do pacote roboflow: em falhas, elas podem trazer a
    chave ou o link de download. Do erro original, mostra só o tipo."""
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield
    except Exception as erro:
        raise Falha(f"Não consegui {descricao} ({type(erro).__name__}). {dica}".strip()) from None


def conecta():
    chave = os.environ.pop("ROBOFLOW_API_KEY", "").strip()
    if not chave:
        chave = getpass.getpass("Chave da API do Roboflow (não aparece): ").strip()
    if not chave:
        raise Falha("Nenhuma chave foi digitada.")
    try:
        from roboflow import Roboflow
    except ImportError:
        raise Falha("O pacote roboflow não está neste ambiente. Ative o "
                    "~/pnaat_edge_ai/aula4/.venv e instale o cliente.") from None
    with etapa("entrar no Roboflow", "Confira a chave e a internet."):
        return Roboflow(api_key=chave).workspace()


def abre_projeto(nome):
    with etapa(f"abrir o projeto '{nome}'", "Veja o ID com o comando listar."):
        return ESPACO.project(nome)


def listar(args):
    if not args.projeto:
        with etapa("listar os projetos"):
            ids = [str(p).rsplit("/", 1)[-1] for p in ESPACO.projects()]
        print("Projetos:" if ids else "Nenhum projeto nesta conta.")
        for nome in ids:
            print(f"  {nome}")
        return
    projeto = abre_projeto(args.projeto)
    with etapa("listar as versões"):
        versoes = projeto.get_version_information()
    if not versoes:
        print("Nenhuma versão: no site, clique em Generate New Version.")
        return
    print(f"Versões de {args.projeto}:")
    for v in versoes:
        numero = str(v.get("id", "?")).rsplit("/", 1)[-1]
        print(f"  {numero}  ({v.get('images', '?')} imagens)")


def enviar(args):
    pasta = Path(args.pasta)
    fotos = sorted(p for p in pasta.glob("*") if p.suffix.lower() in IMAGENS)
    if not fotos:
        raise Falha(f"Nenhuma imagem em {pasta}. Faça a captura antes.")
    projeto = abre_projeto(args.projeto)
    falhas = []
    for n, foto in enumerate(fotos, 1):
        try:
            with etapa("enviar"):
                projeto.upload(str(foto), num_retry_uploads=3)
        except Falha:
            falhas.append(foto.name)
        print(f"\r  {n}/{len(fotos)} | falhas: {len(falhas)}", end="", flush=True)
    print()
    if falhas:
        raise Falha(f"{len(falhas)} imagem(ns) não enviada(s), a começar por "
                    f"{falhas[0]}. Rode o comando de novo.")
    print(f"[OK] {len(fotos)} imagens enviadas.")
    print("Falta, no site: anotar, adicionar ao dataset e gerar a versão.")


def confere_export(pasta):
    """Devolve as classes e a contagem de imagens, ou falha."""
    arquivo = pasta / "data.yaml"
    if not arquivo.is_file():
        raise Falha("A exportação veio sem data.yaml. Nada foi gravado.")
    try:
        dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
        nomes = dados["names"]
    except (yaml.YAMLError, KeyError, TypeError):
        raise Falha("O data.yaml exportado está incompleto. Nada foi gravado.") from None
    classes = list(nomes.values()) if isinstance(nomes, dict) else list(nomes)
    total = {s: len(list((pasta / s / "images").glob("*")))
             for s in ("train", "valid", "test")}
    for split in ("train", "valid"):
        if not total[split]:
            raise Falha(f"A versão não tem imagens em {split}. No site, divida em "
                        "70/15/15 e gere outra versão. Nada foi gravado.")
    return classes, total


def minusculas(pasta, classes):
    """Passa para minúsculas os nomes do data.yaml (mesma ordem), se só a caixa difere."""
    novos = [str(c).lower() for c in classes]    # só a caixa: espaços e grafia não mudam
    if novos == classes or set(novos) != CLASSES:
        return classes
    arquivo = pasta / "data.yaml"
    dados = yaml.safe_load(arquivo.read_text(encoding="utf-8"))
    if isinstance(dados["names"], dict):
        dados["names"] = dict(zip(dados["names"].keys(), novos))
    else:
        dados["names"] = novos
    arquivo.write_text(yaml.safe_dump(dados, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"[OK] Classes {classes} gravadas em minúsculas, na mesma ordem: {novos}")
    return novos


def exportar(args):
    destino = Path(args.destino)
    if destino.exists():
        if not args.refazer:
            raise Falha(f"{destino} já existe. Para baixar de novo e trocar a "
                        "pasta, acrescente --refazer.")
        if input(f"Trocar o conteúdo de {destino}? Digite sim: ").strip().lower() != "sim":
            raise Falha("Cancelado. Nada mudou.")
    projeto = abre_projeto(args.projeto)
    with etapa(f"abrir a versão {args.versao}",
               f"Veja os números com listar --projeto {args.projeto}."):
        versao = projeto.version(args.versao)
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Baixa ao lado e só troca a pasta depois de conferir: um download
    # interrompido nunca fica no lugar do dataset.
    temporaria = Path(tempfile.mkdtemp(prefix=".baixando_", dir=destino.parent))
    try:
        nova = temporaria / "novo"
        print("Baixando...")
        with etapa("baixar o dataset"):
            versao.download(model_format="yolov8", location=str(nova))
        classes, total = confere_export(nova)
        classes = minusculas(nova, classes)
        antigo = temporaria / "antigo"
        if destino.exists():
            destino.rename(antigo)
        try:
            nova.rename(destino)
        except OSError:
            if antigo.exists():
                antigo.rename(destino)      # devolve o dataset anterior
            raise Falha("Não consegui gravar a pasta nova. Nada mudou.") from None
    finally:
        shutil.rmtree(temporaria, ignore_errors=True)
    print(f"[OK] {destino / 'data.yaml'}")
    print(f"Classes: {classes}")
    print("Imagens: " + " | ".join(f"{s} {n}" for s, n in total.items()))
    if set(classes) != CLASSES:
        print(f"[AVISO] As classes esperadas são {sorted(CLASSES)}, e não só na caixa: "
              "corrija os nomes no Roboflow e gere outra versão.")
    if not total["test"]:
        print("[AVISO] Sem imagens em test: a avaliação final vai precisar delas.")


def le_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Dataset do Roboflow")
    sub = p.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("listar", help="mostra os projetos ou as versões")
    s.add_argument("--projeto")
    s.set_defaults(acao=listar)
    s = sub.add_parser("enviar", help="envia as fotos para o projeto")
    s.add_argument("--projeto", required=True)
    s.add_argument("--pasta", default="dataset/raw")
    s.set_defaults(acao=enviar)
    s = sub.add_parser("exportar", help="baixa uma versão em formato YOLOv8")
    s.add_argument("--projeto", required=True)
    s.add_argument("--versao", type=int, required=True)
    s.add_argument("--destino", default="dataset/exports/epi-v1")
    s.add_argument("--refazer", action="store_true",
                   help="troca um export que já existe (pede confirmação)")
    s.set_defaults(acao=exportar)
    return p.parse_args(argv)


def main(argv=None):
    global ESPACO
    args = le_argumentos(argv)
    logging.disable(logging.CRITICAL)    # avisos de rede trazem a URL com a chave
    try:
        ESPACO = conecta()
        args.acao(args)
    except Falha as erro:
        sys.exit(f"[ERRO] {erro}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\n[ERRO] Interrompido.")


if __name__ == "__main__":
    main()
