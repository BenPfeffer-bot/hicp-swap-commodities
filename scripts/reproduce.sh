#!/usr/bin/env bash
# Reconstruit data/ puis reports/ dans l'ordre du README ; écrit aussi les rapports de travail dans data/work/.
# Usage : scripts/reproduce.sh [--from ÉTAPE]   (étapes : voir STEPS)
# Réseau et FRED_API_KEY (.env) requis pour les étapes de fetch ; `--from panel` repart des données en cache.
set -euo pipefail
cd "$(dirname "$0")/.."

# ML gelé (D7) : hors run, à la demande via `uv run python -m src.ml run` / `src.ml_v2 run` et `uv run pytest -m ml`.
STEPS=(market macro breakeven egb futures auctions rfq flash controls panel stats tests)

run_step() {
  case "$1" in
    market)    uv run python -m src.data_market fetch ;;
    macro)     uv run python -m src.data_macro fetch
               uv run python -m src.data_macro calendar
               uv run python -m src.surprise build ;;
    breakeven) uv run python -m src.breakeven fetch
               uv run python -m src.breakeven build
               uv run python -m src.zc_curve build ;;   # courbe ZC HICPxT synthétique
    egb)       uv run python -m src.egb fetch
               uv run python -m src.egb build          # courbe Bund et spreads pays
               uv run python -m src.bund_rv fetch
               uv run python -m src.bund_rv build ;;   # valeur relative Bund par titre
    futures)   uv run python -m src.bund_futures fetch
               uv run python -m src.bund_futures basis ;;  # base et CTD des futures Eurex
    auctions)  uv run python -m src.auctions fetch
               uv run python -m src.auctions build ;;  # adjudications DE et ES
    rfq)       uv run python -m src.rfq_hedge build ;; # événements RFQ ; jamais `test` (test lu une seule fois)
    flash)     uv run python -m src.flash_vintages fetch
               uv run python -m src.flash_vintages build
               uv run python -m src.surprise build ;;  # releases.parquet avec les vraies valeurs flash
    controls)  uv run python -m src.data_controls fetch ;;
    panel)     uv run python -m src.panel build ;;     # toujours après un rebuild de releases.parquet
    stats)     uv run python -m src.stats
               uv run python -m src.stats_v2
               uv run python -m src.stats_v2 summary ;;
    tests)     REQUIRE_DATA=1 uv run pytest -q ;;  # une sortie manquante échoue au lieu de sauter
  esac
}

from="${STEPS[0]}"
case "${1:-}" in
  "") ;;
  --from) from="${2:?usage : scripts/reproduce.sh [--from ÉTAPE]}" ;;
  *) echo "usage : scripts/reproduce.sh [--from ÉTAPE] ; étapes : ${STEPS[*]}" >&2; exit 2 ;;
esac
if [[ " ${STEPS[*]} " != *" $from "* ]]; then
  echo "étape inconnue : $from ; étapes : ${STEPS[*]}" >&2
  exit 2
fi

started=0
for step in "${STEPS[@]}"; do
  [[ "$step" == "$from" ]] && started=1
  [[ $started == 1 ]] || continue
  echo "== $step"
  run_step "$step"
done
