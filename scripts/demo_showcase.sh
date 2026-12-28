#!/usr/bin/env bash
# End-to-end demo showcase script for SchemDTS (#嘉立创EDA AI生态热身赛)
# Usage:
#   bash scripts/demo_showcase.sh          # Fast offline dry-run (no EDA client required)
#   bash scripts/demo_showcase.sh --live   # Full live demo including LCEDA-Pro CLI repair & format validate

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

LIVE_MODE=0
if [[ "${1:-}" == "--live" ]]; then
  LIVE_MODE=1
fi

banner() {
  printf "\n\033[1;36m======================================================================\033[0m\n"
  printf "\033[1;33m  %s\033[0m\n" "$1"
  printf "\033[1;36m======================================================================\033[0m\n\n"
}

export PYTHONPATH="$ROOT_DIR/src"

if [[ "$LIVE_MODE" -eq 1 ]]; then
  banner "Scene 1: Check JLCEDA Pro CLI Bridge (schemdts doctor)"
  python3 -m schemdts doctor
fi

banner "Scene 2: Case 1 (RV1106) -> Generate Linux/Android .dtsi & Bring-up Checklist"
python3 -m schemdts generate benchmarks/case1_android_sensor_board | head -n 65

banner "Scene 3: Case 2 (Buggy Board) -> Driver-Grade Review (6/6 Defects Detected)"
python3 -m schemdts review benchmarks/case2_buggy_bringup_board

if [[ "$LIVE_MODE" -eq 1 ]]; then
  banner "Scene 4: Live CLI Auto-Repair Loop -> Source API Write + format validate + Re-Review"
  TMP_REPAIRED="/tmp/schemdts_demo_case2_repaired"
  python3 -m schemdts repair benchmarks/case2_buggy_bringup_board \
    --out-project "$TMP_REPAIRED"
  echo "Repaired eprj3 saved at: $TMP_REPAIRED"
else
  banner "Scene 4 (Offline Preview): Pre-verified CLI Auto-Repair Report"
  cat benchmarks/case2_buggy_bringup_board/generated/REPAIR_VERIFICATION.md
fi

banner "Scene 5: Case 3 (Rev2 Pin Drift) -> Detect Revision Drifts & Unified Diff Patch"
python3 -m schemdts diff benchmarks/case3_rev2_pin_drift \
  --dts benchmarks/case1_android_sensor_board/generated/rv1106-sensor-board.dtsi

banner "Scene 6: Case 4 (ESP32-S3) -> Cross-Architecture C board_pinmap.h & Full Benchmark"
python3 -m schemdts generate benchmarks/case4_esp32s3_control_board \
  --out-dts /tmp/schemdts_demo_case4.dtsi \
  --out-header /tmp/schemdts_demo_board_pinmap.h
cat /tmp/schemdts_demo_board_pinmap.h

if [[ "$LIVE_MODE" -eq 1 ]]; then
  python3 scripts/run_benchmark.py --live-validate --out /tmp/schemdts_demo_benchmark.md
else
  python3 scripts/run_benchmark.py --out /tmp/schemdts_demo_benchmark.md
fi

banner "Demo Completed Successfully! (#嘉立创EDA AI生态热身赛)"
