#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_DIR="pulsopay-woocommerce"
OUTPUT_ZIP="pulsopay-woocommerce.zip"

cd "$SCRIPT_DIR"

if command -v php >/dev/null 2>&1; then
  while IFS= read -r -d '' file; do
    php -l "$file"
  done < <(find "$PLUGIN_DIR" -name '*.php' -print0)
fi

rm -f "$OUTPUT_ZIP"
zip -r "$OUTPUT_ZIP" "$PLUGIN_DIR" -x "*/.gitkeep" "*/.DS_Store" "*.DS_Store"

echo "Built $SCRIPT_DIR/$OUTPUT_ZIP"
