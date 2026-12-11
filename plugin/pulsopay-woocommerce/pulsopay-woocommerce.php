<?php
/**
 * Plugin Name:       PulsoPay - CoDi® vía PEY para WooCommerce
 * Plugin URI:        https://github.com/Reti500/pulsopay
 * Description:       Acepta pagos instantáneos cuenta a cuenta con CoDi® vía PEY en WooCommerce con dashboard de ahorro en comisiones.
 * Version:           1.1.1
 * Author:            PulsoPay
 * License:           MIT
 * License URI:       https://opensource.org/licenses/MIT
 * Requires at least: 6.0
 * Requires PHP:      8.0
 * WC requires at least: 7.0
 * Text Domain:       pulsopay-woocommerce
 */

defined( 'ABSPATH' ) || exit;

define( 'PULSOPAY_VERSION', '1.1.1' );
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

		add_action( 'wp_ajax_pulsopay_reissue_charge', 'pulsopay_dispatch_ajax_reissue' );
		add_action( 'wp_ajax_nopriv_pulsopay_reissue_charge', 'pulsopay_dispatch_ajax_reissue' );
		add_action( 'wp_ajax_pulsopay_simulate_payment', 'pulsopay_dispatch_ajax_simulate' );
		add_action( 'wp_ajax_nopriv_pulsopay_simulate_payment', 'pulsopay_dispatch_ajax_simulate' );
	}

	$widget_file = PULSOPAY_PLUGIN_DIR . 'includes/class-pulsopay-dashboard-widget.php';
	if ( file_exists( $widget_file ) ) {
		require_once $widget_file;
	}

	$wizard_file = PULSOPAY_PLUGIN_DIR . 'includes/class-pulsopay-wizard.php';
	if ( file_exists( $wizard_file ) ) {
		require_once $wizard_file;
	}
}
add_action( 'plugins_loaded', 'pulsopay_init_plugin', 11 );

/**
 * Dispatch AJAX charge reissue even when WooCommerce does not instantiate payment gateways.
 */
function pulsopay_dispatch_ajax_reissue() {
	if ( class_exists( 'WC_Gateway_PulsoPay' ) ) {
		( new WC_Gateway_PulsoPay() )->ajax_reissue_charge();
	}
}

/**
 * Dispatch AJAX demo payment simulation even when WooCommerce does not instantiate payment gateways.
 */
function pulsopay_dispatch_ajax_simulate() {
	if ( class_exists( 'WC_Gateway_PulsoPay' ) ) {
		( new WC_Gateway_PulsoPay() )->ajax_simulate_payment();
	}
}

/**
 * Register PulsoPay payment method integration for WooCommerce Checkout Block.
 */
function pulsopay_register_blocks_support() {
	if ( ! class_exists( '\Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType' ) ) {
		return;
	}

	$blocks_file = PULSOPAY_PLUGIN_DIR . 'includes/class-pulsopay-blocks-support.php';
	if ( ! file_exists( $blocks_file ) ) {
		return;
	}

	require_once $blocks_file;

	add_action(
		'woocommerce_blocks_payment_method_type_registration',
		function ( \Automattic\WooCommerce\Blocks\Payments\PaymentMethodRegistry $payment_method_registry ) {
			$payment_method_registry->register( new PulsoPay_Blocks_Support() );
		}
	);
}
add_action( 'woocommerce_blocks_loaded', 'pulsopay_register_blocks_support' );
