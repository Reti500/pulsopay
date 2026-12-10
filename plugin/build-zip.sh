#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_DIR="pulsopay-woocommerce"

cd "$SCRIPT_DIR"

VERSION="$(sed -n 's/^[[:space:]]*\*[[:space:]]*Version:[[:space:]]*\([0-9A-Za-z._-]*\).*/\1/p' "$PLUGIN_DIR/pulsopay-woocommerce.php" | head -n 1)"
if [ -z "$VERSION" ]; then
  echo "Error: could not extract Version from $PLUGIN_DIR/pulsopay-woocommerce.php" >&2
  exit 1
fi

OUTPUT_ZIP="../pulsopay-${VERSION}.zip"

if command -v php >/dev/null 2>&1; then
  while IFS= read -r -d '' file; do
    php -l "$file"
  done < <(find "$PLUGIN_DIR" -name '*.php' -print0)
fi

rm -f "$OUTPUT_ZIP"
zip -r "$OUTPUT_ZIP" "$PLUGIN_DIR" -x "*/.gitkeep" "*/.DS_Store" "*.DS_Store"

echo "Built $(dirname "$SCRIPT_DIR")/pulsopay-${VERSION}.zip"
