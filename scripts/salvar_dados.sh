#!/usr/bin/env bash
# Grava na main, em nome do robô: salvar_dados.sh "mensagem" caminho [caminho ...]   (usado no Actions)
set -euo pipefail
mensagem=$1; shift
git config user.name "maquinario-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -- "$@"
if git diff --cached --quiet; then echo "nada novo"; exit 0; fi
git commit -q -m "$mensagem"
for n in 1 2 3; do
  if git pull --rebase origin main && git push origin HEAD:main; then exit 0; fi
  git rebase --abort 2>/dev/null || true
  echo "push recusado; nova tentativa ($n)"; sleep 10
done
echo "::error::não consegui enviar para a main"; exit 1
