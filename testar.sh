#!/bin/sh
# Roda cada módulo de teste num processo, todos ao mesmo tempo. São isolados: pasta temporária e porta livre.
cd "$(dirname "$0")" || exit 1
saida=$(mktemp -d); trap 'rm -rf "$saida"' EXIT
for f in tests/test_*.py; do
  m=$(basename "$f" .py)
  ( timeout 120 python3 -m unittest "tests.$m" >"$saida/$m" 2>&1; echo $? >"$saida/$m.rc" ) &
done
wait
ruim=0
for f in tests/test_*.py; do
  m=$(basename "$f" .py)
  if [ "$(cat "$saida/$m.rc")" = 0 ]; then echo "ok    $m: $(grep '^Ran' "$saida/$m")"; else ruim=1; echo "FALHA $m"; cat "$saida/$m"; fi
done
exit $ruim
