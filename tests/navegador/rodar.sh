#!/bin/sh
# Abre a demonstração e passa por todas as telas num navegador de verdade. Uso: rodar.sh <pasta do playwright> <chromium> [pasta das fotos]
cd "$(dirname "$0")/../.." || exit 1
fotos=${3:-$(mktemp -d)}; mkdir -p "$fotos/telas"; log=$(mktemp)
python3 -u -m jarvis5 demo --porta 3156 >"$log" 2>&1 & pid=$!
trap 'kill $pid 2>/dev/null; rm -f "$log"' EXIT
for _ in 1 2 3 4 5 6 7 8 9 10; do grep -q '^Jarvis' "$log" && break; sleep 0.3; done
timeout 60 node tests/navegador/ver.cjs "$1" "$(sed -n 's/^Senha.*: //p' "$log")" "$fotos" "$2"
echo "fotos em $fotos/telas"
