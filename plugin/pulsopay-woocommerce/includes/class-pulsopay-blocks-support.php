<?php
/**
 * PulsoPay WooCommerce Blocks Payment Method Support.
 *
 * @package PulsoPay
 */

defined( 'ABSPATH' ) || exit;

use Automattic\WooCommerce\Blocks\Payments\Integrations\AbstractPaymentMethodType;

/**
 * Class PulsoPay_Blocks_Support
 */
final class PulsoPay_Blocks_Support extends AbstractPaymentMethodType {

	/**
	 * Payment method name/id matching WC_Gateway_PulsoPay::$id.
	 *
	 * @var string
	 */
	protected $name = 'pulsopay_codi';

	/**
	 * Gateway settings.
	 *
	 * @var array
	 */
	protected $settings = array();

	/**
	 * Initialize settings for the payment method.
	 */
	public function initialize() {
		$this->settings = get_option( 'woocommerce_pulsopay_codi_settings', array() );
	}

	/**
	 * Return whether the payment method is active and configured for Blocks checkout.
	 *
	 * @return bool
	 */
	public function is_active(): bool {
		$enabled     = isset( $this->settings['enabled'] ) && 'yes' === $this->settings['enabled'];
		$pey_api_key = ! empty( $this->settings['pey_api_key'] );
		$aws_api_url = ! empty( $this->settings['aws_api_url'] );
		$enable_qr   = ! isset( $this->settings['enable_qr'] ) || 'yes' === $this->settings['enable_qr'];
		$enable_push = ! isset( $this->settings['enable_push'] ) || 'yes' === $this->settings['enable_push'];

		return $enabled && $pey_api_key && $aws_api_url && ( $enable_qr || $enable_push );
	}

	/**
	 * Register and return script handles for the Checkout Block.
	 *
	 * @return array
	 */
	public function get_payment_method_script_handles(): array {
		wp_register_script(
			'pulsopay-blocks-integration',
			PULSOPAY_PLUGIN_URL . 'assets/js/pulsopay-blocks.js',
			array(
				'wc-blocks-registry',
				'wc-settings',
				'wp-element',
				'wp-html-entities',
			),
			PULSOPAY_VERSION,
			true
		);

		return array( 'pulsopay-blocks-integration' );
	}

	/**
	 * Expose safe non-secret gateway configuration to the Checkout Block frontend.
	 *
	 * @return array
	 */
	public function get_payment_method_data(): array {
		$enable_qr   = ! isset( $this->settings['enable_qr'] ) || 'yes' === $this->settings['enable_qr'];
		$enable_push = ! isset( $this->settings['enable_push'] ) || 'yes' === $this->settings['enable_push'];

		return array(
			'title'       => ! empty( $this->settings['title'] )
				? $this->settings['title']
				: __( 'Pago con CoDi® (Sin comisiones)', 'pulsopay-woocommerce' ),
			'description' => ! empty( $this->settings['description'] )
				? $this->settings['description']
				: __( 'Paga al instante desde la app de tu banco escaneando un código QR o por notificación Push a tu celular.', 'pulsopay-woocommerce' ),
			'icon'        => PULSOPAY_PLUGIN_URL . 'assets/img/pulsopay-icon.svg',
			'enableQr'    => $enable_qr,
			'enablePush'  => $enable_push,
			'supports'    => array( 'products' ),
		);
	}
}
