<?php
/**
 * PulsoPay WooCommerce Payment Gateway.
 *
 * @package PulsoPay
 */

defined( 'ABSPATH' ) || exit;

/**
 * WC_Gateway_PulsoPay class.
 */
class WC_Gateway_PulsoPay extends WC_Payment_Gateway {

	/**
	 * Store identifier sent to AWS DynamoDB.
	 *
	 * @var string
	 */
	public string $store_id = '';

	/**
	 * PEY API key.
	 *
	 * @var string
	 */
	public string $pey_api_key = '';

	/**
	 * AWS HTTP API Gateway base URL.
	 *
	 * @var string
	 */
	public string $aws_api_url = '';

	/**
	 * Shared HMAC secret for AWS <-> WooCommerce callbacks.
	 *
	 * @var string
	 */
	public string $shared_secret = '';

	/**
	 * Whether dynamic QR payments are enabled.
	 *
	 * @var bool
	 */
	public bool $enable_qr = true;

	/**
	 * Whether 10-digit Push notification payments are enabled.
	 *
	 * @var bool
	 */
	public bool $enable_push = true;

	/**
	 * Whether judge/demo simulation mode is enabled.
	 *
	 * @var bool
	 */
	public bool $demo_mode = false;

	/**
	 * Secret sent in X-Demo-Secret when demo_mode is active.
	 *
	 * @var string
	 */
	public string $demo_secret = '';

	/**
	 * Constructor.
	 */
	public function __construct() {
		$this->id                 = 'pulsopay_codi';
		$this->icon               = '';
		$this->has_fields         = true;
		$this->method_title       = __( 'PulsoPay (CoDi® vía PEY)', 'pulsopay-woocommerce' );
		$this->method_description = __( 'Acepta pagos instantáneos cuenta a cuenta con CoDi® vía PEY con 0% de comisión.', 'pulsopay-woocommerce' );
		$this->supports           = array( 'products' );

		$this->init_form_fields();
		$this->init_settings();

		$this->enabled       = $this->get_option( 'enabled', 'no' );
		$this->title         = $this->get_option( 'title', __( 'Pago con CoDi® (Sin comisiones)', 'pulsopay-woocommerce' ) );
		$this->description   = $this->get_option( 'description', __( 'Paga al instante desde la app de tu banco escaneando un código QR o por notificación Push a tu celular.', 'pulsopay-woocommerce' ) );
		$this->store_id      = $this->get_option( 'store_id', $this->get_default_store_id() );
		$this->pey_api_key   = $this->get_option( 'pey_api_key', '' );
		$this->aws_api_url   = untrailingslashit( $this->get_option( 'aws_api_url', '' ) );
		$this->shared_secret = $this->get_option( 'shared_secret', '' );
		$this->enable_qr     = 'yes' === $this->get_option( 'enable_qr', 'yes' );
		$this->enable_push   = 'yes' === $this->get_option( 'enable_push', 'yes' );
		$this->demo_mode     = 'yes' === $this->get_option( 'demo_mode', 'no' );
		$this->demo_secret   = $this->get_option( 'demo_secret', '' );

		add_action(
			'woocommerce_update_options_payment_gateways_' . $this->id,
			array( $this, 'process_admin_options' )
		);
	}

	/**
	 * Derive a deterministic default store_id from the WordPress site host.
	 *
	 * @return string
	 */
	protected function get_default_store_id(): string {
		$host = wp_parse_url( home_url(), PHP_URL_HOST );
		return $host ? sanitize_key( $host ) : 'default-store';
	}

	/**
	 * Define admin settings fields.
	 */
	public function init_form_fields() {
		$this->form_fields = array(
			'enabled'       => array(
				'title'   => __( 'Activar / Desactivar', 'pulsopay-woocommerce' ),
				'type'    => 'checkbox',
				'label'   => __( 'Activar PulsoPay (CoDi® vía PEY)', 'pulsopay-woocommerce' ),
				'default' => 'no',
			),
			'title'         => array(
				'title'       => __( 'Título en Checkout', 'pulsopay-woocommerce' ),
				'type'        => 'text',
				'description' => __( 'Título que verá el cliente durante el pago.', 'pulsopay-woocommerce' ),
				'default'     => __( 'Pago con CoDi® (Sin comisiones)', 'pulsopay-woocommerce' ),
				'desc_tip'    => true,
			),
			'description'   => array(
				'title'       => __( 'Descripción', 'pulsopay-woocommerce' ),
				'type'        => 'textarea',
				'description' => __( 'Texto explicativo mostrado debajo del método de pago.', 'pulsopay-woocommerce' ),
				'default'     => __( 'Paga al instante desde la app de tu banco escaneando un código QR o por notificación Push a tu celular.', 'pulsopay-woocommerce' ),
				'desc_tip'    => true,
			),
			'store_id'      => array(
				'title'       => __( 'Store ID', 'pulsopay-woocommerce' ),
				'type'        => 'text',
				'description' => __( 'Identificador único de esta tienda para agrupar cobros y métricas de ahorro en AWS.', 'pulsopay-woocommerce' ),
				'default'     => $this->get_default_store_id(),
				'desc_tip'    => true,
			),
			'pey_api_key'   => array(
				'title'       => __( 'PEY API Key', 'pulsopay-woocommerce' ),
				'type'        => 'password',
				'description' => __( 'Llave Bearer de tu cuenta en PEY (pey.mx).', 'pulsopay-woocommerce' ),
				'default'     => '',
				'desc_tip'    => true,
			),
			'aws_api_url'   => array(
				'title'       => __( 'URL del API Gateway (AWS)', 'pulsopay-woocommerce' ),
				'type'        => 'text',
				'description' => __( 'Endpoint base generado por AWS CDK (ejemplo: https://xxxx.execute-api.us-east-1.amazonaws.com).', 'pulsopay-woocommerce' ),
				'placeholder' => 'https://xxxx.execute-api.us-east-1.amazonaws.com',
				'default'     => '',
				'desc_tip'    => true,
			),
			'shared_secret' => array(
				'title'       => __( 'Secreto Compartido HMAC (WC_SHARED_SECRET)', 'pulsopay-woocommerce' ),
				'type'        => 'password',
				'description' => __( 'Debe coincidir con WC_SHARED_SECRET en AWS Lambda para validar callbacks de pago.', 'pulsopay-woocommerce' ),
				'default'     => '',
				'desc_tip'    => true,
			),
			'enable_qr'     => array(
				'title'   => __( 'Habilitar CoDi® QR', 'pulsopay-woocommerce' ),
				'type'    => 'checkbox',
				'label'   => __( 'Permitir pagos escaneando código QR / Deep Link', 'pulsopay-woocommerce' ),
				'default' => 'yes',
			),
			'enable_push'   => array(
				'title'   => __( 'Habilitar CoDi® Push', 'pulsopay-woocommerce' ),
				'type'    => 'checkbox',
				'label'   => __( 'Permitir solicitud de pago Push a celular (10 dígitos)', 'pulsopay-woocommerce' ),
				'default' => 'yes',
			),
			'demo_mode'     => array(
				'title'       => __( 'Modo Demo (Jueces / Pruebas)', 'pulsopay-woocommerce' ),
				'type'        => 'checkbox',
				'label'       => __( 'Mostrar botón para simular pago CoDi en la pantalla de cobro', 'pulsopay-woocommerce' ),
				'default'     => 'no',
				'description' => __( 'Desactivar en producción. Requiere configurar el Secreto Demo.', 'pulsopay-woocommerce' ),
			),
			'demo_secret'   => array(
				'title'       => __( 'Secreto Demo (X-Demo-Secret)', 'pulsopay-woocommerce' ),
				'type'        => 'password',
				'description' => __( 'Debe coincidir con DEMO_SIMULATE_SECRET en AWS cuando el Modo Demo está activo.', 'pulsopay-woocommerce' ),
				'default'     => '',
				'desc_tip'    => true,
			),
		);
	}

	/**
	 * Check whether the gateway is configured and available at checkout.
	 *
	 * @return bool
	 */
	public function is_available(): bool {
		if ( ! parent::is_available() ) {
			return false;
		}
		if ( empty( $this->pey_api_key ) || empty( $this->aws_api_url ) ) {
			return false;
		}
		if ( ! $this->enable_qr && ! $this->enable_push ) {
			return false;
		}
		return true;
	}

	/**
	 * Render QR / Push selector and optional 10-digit phone input on checkout.
	 */
	public function payment_fields() {
		if ( $this->description ) {
			echo '<p>' . wp_kses_post( wpautop( wptexturize( $this->description ) ) ) . '</p>';
		}

		$default_mode = $this->enable_qr ? 'qr' : 'push';
		?>
		<fieldset id="wc-<?php echo esc_attr( $this->id ); ?>-form" class="wc-payment-form">
			<?php if ( $this->enable_qr && $this->enable_push ) : ?>
				<p class="form-row form-row-wide">
					<label><?php esc_html_e( 'Modalidad de pago CoDi®', 'pulsopay-woocommerce' ); ?></label>
					<label style="display:block; margin-top:4px; font-weight:normal;">
						<input type="radio" name="pulsopay_mode" value="qr" <?php checked( $default_mode, 'qr' ); ?> />
						<?php esc_html_e( 'Código QR / Deep Link bancario', 'pulsopay-woocommerce' ); ?>
					</label>
					<label style="display:block; margin-top:4px; font-weight:normal;">
						<input type="radio" name="pulsopay_mode" value="push" <?php checked( $default_mode, 'push' ); ?> />
						<?php esc_html_e( 'Notificación Push a mi celular (10 dígitos)', 'pulsopay-woocommerce' ); ?>
					</label>
				</p>
			<?php else : ?>
				<input type="hidden" name="pulsopay_mode" value="<?php echo esc_attr( $default_mode ); ?>" />
			<?php endif; ?>

			<?php if ( $this->enable_push ) : ?>
				<p id="pulsopay-phone-row" class="form-row form-row-wide" style="<?php echo ( 'push' === $default_mode ) ? '' : 'display:none;'; ?>">
					<label for="pulsopay_phone">
						<?php esc_html_e( 'Número celular (10 dígitos)', 'pulsopay-woocommerce' ); ?>
						<span class="required">*</span>
					</label>
					<input
						id="pulsopay_phone"
						name="pulsopay_phone"
						type="tel"
						inputmode="numeric"
						maxlength="10"
						pattern="\d{10}"
						autocomplete="tel-national"
						placeholder="5512345678"
						class="input-text"
					/>
				</p>
			<?php endif; ?>
		</fieldset>

		<?php if ( $this->enable_qr && $this->enable_push ) : ?>
		<script>
			(function() {
				var radios = document.querySelectorAll('input[name="pulsopay_mode"]');
				var phoneRow = document.getElementById('pulsopay-phone-row');
				if (!radios.length || !phoneRow) return;
				function togglePhone() {
					var selected = document.querySelector('input[name="pulsopay_mode"]:checked');
					phoneRow.style.display = (selected && selected.value === 'push') ? '' : 'none';
				}
				radios.forEach(function(radio) {
					radio.addEventListener('change', togglePhone);
				});
				togglePhone();
			})();
		</script>
		<?php endif;
	}

	/**
	 * Validate checkout fields before order creation.
	 *
	 * @return bool
	 */
	public function validate_fields(): bool {
		// phpcs:ignore WordPress.Security.NonceVerification.Missing -- WooCommerce checkout verifies its own nonce prior to validate_fields().
		$mode = isset( $_POST['pulsopay_mode'] ) ? sanitize_text_field( wp_unslash( $_POST['pulsopay_mode'] ) ) : '';
		if ( ! in_array( $mode, array( 'qr', 'push' ), true ) ) {
			wc_add_notice( __( 'Selecciona una modalidad de pago CoDi® válida (QR o Push).', 'pulsopay-woocommerce' ), 'error' );
			return false;
		}

		if ( 'qr' === $mode && ! $this->enable_qr ) {
			wc_add_notice( __( 'La modalidad CoDi® QR no está habilitada.', 'pulsopay-woocommerce' ), 'error' );
			return false;
		}

		if ( 'push' === $mode ) {
			if ( ! $this->enable_push ) {
				wc_add_notice( __( 'La modalidad CoDi® Push no está habilitada.', 'pulsopay-woocommerce' ), 'error' );
				return false;
			}
			// phpcs:ignore WordPress.Security.NonceVerification.Missing
			$raw_phone = isset( $_POST['pulsopay_phone'] ) ? sanitize_text_field( wp_unslash( $_POST['pulsopay_phone'] ) ) : '';
			$digits    = preg_replace( '/\D+/', '', $raw_phone );
			if ( 10 !== strlen( $digits ) ) {
				wc_add_notice( __( 'Ingresa un número celular válido de 10 dígitos para recibir la notificación CoDi® Push.', 'pulsopay-woocommerce' ), 'error' );
				return false;
			}
		}

		return true;
	}
}
