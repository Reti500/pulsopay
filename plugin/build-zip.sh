#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
WC_PLUGIN_DIR="pulsopay-woocommerce"
WP_PLUGIN_DIR="pulsopay-wp"

cd "$SCRIPT_DIR"

VERSION="$(sed -n 's/^[[:space:]]*\*[[:space:]]*Version:[[:space:]]*\([0-9A-Za-z._-]*\).*/\1/p' "$WC_PLUGIN_DIR/pulsopay-woocommerce.php" | head -n 1)"
if [ -z "$VERSION" ]; then
  echo "Error: could not extract Version from $WC_PLUGIN_DIR/pulsopay-woocommerce.php" >&2
  exit 1
fi

package_plugin() {
  local dir_name="$1"
  local zip_name="${dir_name}-${VERSION}.zip"
  local out_path="../${zip_name}"

  if command -v php >/dev/null 2>&1; then
    while IFS= read -r -d '' file; do
      php -l "$file"
    done < <(find "$dir_name" -name '*.php' -print0)
  fi

  rm -f "$out_path"
  zip -r "$out_path" "$dir_name" -x "*/.gitkeep" "*/.DS_Store" "*.DS_Store"
  echo "Built ${ROOT_DIR}/${zip_name}"
}

package_plugin "$WC_PLUGIN_DIR"

if [ -d "$WP_PLUGIN_DIR" ] && [ -f "$WP_PLUGIN_DIR/pulsopay-wp.php" ]; then
  package_plugin "$WP_PLUGIN_DIR"
fi
