<?php
/**
 * Plugin Name:       PulsoPay - CoDi® vía PEY para WooCommerce
 * Plugin URI:        https://github.com/Reti500/pulsopay
 * Description:       Acepta pagos instantáneos cuenta a cuenta con CoDi® vía PEY en WooCommerce con dashboard de ahorro en comisiones.
 * Version:           1.0.0
 * Author:            PulsoPay
 * License:           MIT
 * License URI:       https://opensource.org/licenses/MIT
 * Requires at least: 6.0
 * Requires PHP:      8.0
 * WC requires at least: 7.0
 * Text Domain:       pulsopay-woocommerce
 */

defined( 'ABSPATH' ) || exit;

define( 'PULSOPAY_VERSION', '1.0.0' );
define( 'PULSOPAY_PLUGIN_FILE', __FILE__ );
define( 'PULSOPAY_PLUGIN_DIR', plugin_dir_path( __FILE__ ) );
define( 'PULSOPAY_PLUGIN_URL', plugin_dir_url( __FILE__ ) );

/**
 * Declare compatibility with WooCommerce High-Performance Order Storage (HPOS).
 */
add_action(
	'before_woocommerce_init',
	function () {
		if ( class_exists( '\Automattic\WooCommerce\Utilities\FeaturesUtil' ) ) {
			\Automattic\WooCommerce\Utilities\FeaturesUtil::declare_compatibility(
				'custom_order_tables',
				__FILE__,
				true
			);
		}
	}
);

/**
 * Show an admin notice when WooCommerce is inactive.
 */
function pulsopay_missing_woocommerce_notice() {
	if ( ! current_user_can( 'activate_plugins' ) ) {
		return;
	}
	printf(
		'<div class="notice notice-error"><p>%s</p></div>',
		esc_html__( 'PulsoPay requiere que WooCommerce esté instalado y activo para funcionar.', 'pulsopay-woocommerce' )
	);
}

/**
 * Register PulsoPay payment gateway with WooCommerce.
 *
 * @param array $gateways Existing payment gateways.
 * @return array
 */
function pulsopay_add_gateway_class( $gateways ) {
	if ( class_exists( 'WC_Gateway_PulsoPay' ) ) {
		$gateways[] = 'WC_Gateway_PulsoPay';
	}
	return $gateways;
}

/**
 * Bootstrap PulsoPay plugin after all plugins are loaded.
 */
function pulsopay_init_plugin() {
	if ( ! class_exists( 'WC_Payment_Gateway' ) ) {
		add_action( 'admin_notices', 'pulsopay_missing_woocommerce_notice' );
		return;
	}

	$gateway_file = PULSOPAY_PLUGIN_DIR . 'includes/class-wc-gateway-pulsopay.php';
	if ( file_exists( $gateway_file ) ) {
		require_once $gateway_file;
		add_filter( 'woocommerce_payment_gateways', 'pulsopay_add_gateway_class' );
	}

	$widget_file = PULSOPAY_PLUGIN_DIR . 'includes/class-pulsopay-dashboard-widget.php';
	if ( file_exists( $widget_file ) ) {
		require_once $widget_file;
	}
}
add_action( 'plugins_loaded', 'pulsopay_init_plugin', 11 );
