# Git em dois computadores — yolo-edge-api

Este guia usa o **PowerShell do Windows**. O repositório é `anderson-ferreira-83/yolo-edge-api`, na branch `main`. No notebook usado na Aula 6, o clone fica em `$HOME\yolo-edge-api` e o ambiente Python em `$HOME\aula6\.venv`.

## O que cada comando sincroniza

| Ferramenta | Leva o quê? |
|---|---|
| `git pull` / `git push` | Código, textos, configurações e ponteiros `.dvc` entre o computador e o GitHub. |
| `dvc pull` / `dvc push` | Dataset e pesos do modelo entre o computador e o armazenamento DVC no Raspberry Pi. |

Mudanças ainda sem `git commit` ficam só no computador onde foram feitas. Um `git push` **não implanta** automaticamente a nova versão no Raspberry Pi: o CI testa e publica um candidato; a implantação é uma etapa separada.

## 1. Preparar um computador novo (uma vez)

Se o projeto já está nesse computador, vá direto à seção 2. Caso contrário:

```powershell
cd $HOME
git clone https://github.com/anderson-ferreira-83/yolo-edge-api.git
cd .\yolo-edge-api
git remote -v
git branch --show-current
```

O remoto deve ser `origin` e a branch, `main`. Antes do primeiro commit **nesse clone**, configure sua identidade. Use seu endereço `noreply` real do GitHub, sem colocá-lo neste guia:

```powershell
git config user.name "Seu nome"
git config user.email "seu-endereco-noreply-do-github"
```

Essas duas configurações valem só para este repositório. O primeiro `git push` no notebook pode pedir autenticação no navegador; esse login não foi conferido no teste de 26/12.

## 2. Trazer mudanças feitas no outro computador

No **notebook** ou no **outro PC**, dentro do clone (ajuste o `cd` se a pasta estiver em outro lugar):

```powershell
cd "$HOME\yolo-edge-api"
git status --short
git pull --ff-only origin main
git log -1 --oneline
```

`git status --short` deve estar vazio antes do pull. Se aparecerem arquivos modificados, confira-os com `git diff` e salve seu trabalho em um commit antes de continuar. `git log -1` mostra o commit que chegou.

Se você também precisa dos **dados ou modelos** no notebook, ative o ambiente da Aula 6 e puxe os alvos necessários:

```powershell
& "$HOME\aula6\.venv\Scripts\Activate.ps1"
dvc remote list
dvc pull dataset/exports/epi-v1
dvc pull models/yolo-epi.pt
```

Use apenas o `dvc pull` do alvo de que precisa. O endereço do armazenamento DVC fica em `.dvc/config.local`, que **não vai para o GitHub**. Num clone novo, configure esse remoto com o endereço e usuário reais do Pi, seguindo a Aula 6, antes de rodar `dvc pull`.

## 3. Mudar código ou texto e enviar ao GitHub

Comece pela seção 2, faça a edição e confira exatamente o que mudou:

```powershell
git status --short
git diff --check
git diff
```

Adicione **só os arquivos que quer publicar**. O exemplo abaixo usa `app/main.py`; troque pelo arquivo que você editou:

```powershell
git add app/main.py
git diff --cached --stat
git commit -m "fix: descreve a correção"
git push origin main
```

Depois, confira o commit no outro computador com os comandos da seção 2. Veja também o resultado do CI em [Actions](https://github.com/anderson-ferreira-83/yolo-edge-api/actions). Não inclua senha, token, `.env`, `.venv`, fotos de teste ou pesos `.pt` no commit.

## 4. Se mudou o modelo ou dataset

O arquivo grande vai pelo DVC; o Git guarda o ponteiro. Exemplo para o modelo `yolo-epi.pt`, depois de validar a nova versão:

```powershell
& "$HOME\aula6\.venv\Scripts\Activate.ps1"
cd "$HOME\yolo-edge-api"
dvc add models/yolo-epi.pt
dvc push models/yolo-epi.pt
git add models/yolo-epi.pt.dvc
git diff --cached --stat
git commit -m "model: atualiza yolo-epi"
git push origin main
```

No outro computador, rode `git pull --ff-only origin main` e depois `dvc pull models/yolo-epi.pt`. Para o dataset, use o alvo `dataset/exports/epi-v1`. O `dvc push` usa o armazenamento no Pi e pode pedir a senha SSH; ela não deve ser salva no repositório.

## 5. Se o Git disser que houve conflito

Se o `git push` for recusado porque o outro computador enviou commits, **não use `--force`**. Primeiro veja o estado:

```powershell
git status --short
git fetch origin
git log --oneline --graph --decorate --all -10
```

Se suas edições já estão em um commit e o diretório está limpo, traga os commits do GitHub e reaplique o seu:

```powershell
git pull --rebase origin main
git push origin main
```

Se o rebase parar por conflito, abra os arquivos indicados por `git status`, escolha o conteúdo correto e use `git add CAMINHO_DO_ARQUIVO` seguido de `git rebase --continue`. Para voltar ao estado anterior ao rebase, use `git rebase --abort`. Não apague arquivos ou use `git reset --hard` para tentar resolver o conflito.

**Roteiro de bolso:** antes de editar, `git pull --ff-only`; depois de editar, `git diff` → `git add` → `git commit` → `git push`; no outro computador, `git pull --ff-only`. Use `dvc pull/push` quando houver dados ou modelos.
