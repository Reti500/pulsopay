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
		$this->icon               = PULSOPAY_PLUGIN_URL . 'assets/img/pulsopay-icon.svg';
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
		add_action(
			'woocommerce_receipt_' . $this->id,
			array( $this, 'render_receipt_page' )
		);
		add_action(
			'woocommerce_thankyou_' . $this->id,
			array( $this, 'maybe_empty_cart_on_thankyou' )
		);
		add_action( 'woocommerce_api_pey_codi_webhook', array( $this, 'handle_aws_webhook' ) );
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
				'title'       => __( 'Modo Demo', 'pulsopay-woocommerce' ),
				'type'        => 'checkbox',
				'label'       => __( 'Mostrar botón para simular pago CoDi en la pantalla de cobro', 'pulsopay-woocommerce' ),
				'default'     => 'no',
				'description' => __( 'Desactivar en producción. Requiere configurar el Secreto Demo.', 'pulsopay-woocommerce' ),
			),
			'demo_secret'   => array(
				'title'       => __( 'Secreto Demo', 'pulsopay-woocommerce' ),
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

	/**
	 * Request a new CoDi charge from the AWS backend and persist order metadata.
	 *
	 * @param WC_Order $order WooCommerce order instance.
	 * @param string   $mode  Charge mode ('qr' or 'push').
	 * @param string   $phone 10-digit phone number when mode is 'push'.
	 * @return array|WP_Error Decoded charge payload or WP_Error on failure.
	 */
	public function create_aws_charge( WC_Order $order, string $mode, string $phone = '' ) {
		// Read order total strictly from server-side PHP order object, never from frontend input.
		$amount_cents = (int) round( (float) $order->get_total() * 100 );
		if ( $amount_cents <= 0 ) {
			return new WP_Error( 'pulsopay_invalid_amount', __( 'El monto de la orden debe ser mayor a cero.', 'pulsopay-woocommerce' ) );
		}

		$callback_url = WC()->api_request_url( 'pey_codi_webhook' );
		$payload      = array(
			'store_id'        => $this->store_id ?: $this->get_default_store_id(),
			'order_id'        => (string) $order->get_id(),
			'amount_cents'    => $amount_cents,
			'type'            => $mode,
			'wc_callback_url' => $callback_url,
			'pey_api_key'     => $this->pey_api_key,
			'concept'         => sprintf( 'Pedido #%s', $order->get_order_number() ),
		);

		if ( 'push' === $mode && '' !== $phone ) {
			$payload['phone'] = $phone;
		}

		$endpoint  = $this->aws_api_url . '/charges';
		$logger    = function_exists( 'wc_get_logger' ) ? wc_get_logger() : null;
		$json_body = wp_json_encode( $payload );
		$timestamp = (string) time();
		$signature = hash_hmac( 'sha256', $timestamp . '.' . $json_body, $this->shared_secret );

		$response = wp_remote_post(
			$endpoint,
			array(
				'timeout' => 15,
				'headers' => array(
					'Content-Type'         => 'application/json',
					'Accept'               => 'application/json',
					'X-PulsoPay-Timestamp' => $timestamp,
					'X-PulsoPay-Signature' => $signature,
				),
				'body'    => $json_body,
			)
		);

		if ( is_wp_error( $response ) ) {
			if ( $logger ) {
				$logger->error(
					sprintf( 'PulsoPay WP_Error calling %s: %s', $endpoint, $response->get_error_message() ),
					array( 'source' => 'pulsopay-codi' )
				);
			}
			return new WP_Error(
				'pulsopay_connection_error',
				__( 'No fue posible generar el cobro CoDi® en este momento. Intenta de nuevo.', 'pulsopay-woocommerce' )
			);
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$raw_body    = wp_remote_retrieve_body( $response );
		$data        = json_decode( $raw_body, true );

		if ( $status_code < 200 || $status_code >= 300 || ! is_array( $data ) || empty( $data['pey_reference'] ) ) {
			if ( $logger ) {
				$logger->error(
					sprintf( 'PulsoPay HTTP %d from %s | Body: %s', $status_code, $endpoint, $raw_body ),
					array( 'source' => 'pulsopay-codi' )
				);
			}

			return new WP_Error(
				'pulsopay_api_error',
				__( 'No fue posible generar el cobro CoDi® en este momento. Intenta de nuevo.', 'pulsopay-woocommerce' )
			);
		}

		$pey_reference = sanitize_text_field( (string) $data['pey_reference'] );
		$qr_data       = ! empty( $data['qr_data'] ) ? (string) $data['qr_data'] : '';
		$deep_link     = ! empty( $data['deep_link'] ) ? esc_url_raw( (string) $data['deep_link'] ) : '';
		$expires_at    = isset( $data['expires_at'] ) ? absint( $data['expires_at'] ) : ( time() + 600 );

		$order->update_meta_data( '_pulsopay_pey_reference', $pey_reference );
		$order->update_meta_data( '_pulsopay_charge_type', $mode );
		$order->update_meta_data( '_pulsopay_qr_data', $qr_data );
		$order->update_meta_data( '_pulsopay_deep_link', $deep_link );
		$order->update_meta_data( '_pulsopay_expires_at', $expires_at );
		if ( 'push' === $mode && '' !== $phone ) {
			$order->update_meta_data( '_pulsopay_phone', $phone );
		}

		$order->add_order_note(
			sprintf(
				/* translators: 1: charge type, 2: PEY reference */
				__( 'Cobro CoDi® (%1$s) generado vía PEY. Referencia: %2$s', 'pulsopay-woocommerce' ),
				strtoupper( $mode ),
				$pey_reference
			)
		);
		$order->save();

		return $data;
	}

	/**
	 * Process the WooCommerce payment and redirect to the CoDi order-pay screen.
	 *
	 * @param int $order_id Order ID.
	 * @return array
	 */
	public function process_payment( $order_id ): array {
		$order = wc_get_order( $order_id );
		if ( ! $order ) {
			wc_add_notice( __( 'No se encontró la orden solicitada.', 'pulsopay-woocommerce' ), 'error' );
			return array( 'result' => 'failure' );
		}

		// phpcs:ignore WordPress.Security.NonceVerification.Missing -- WooCommerce checkout verifies its own nonce before process_payment().
		$mode = isset( $_POST['pulsopay_mode'] ) ? sanitize_text_field( wp_unslash( $_POST['pulsopay_mode'] ) ) : '';
		if ( ! in_array( $mode, array( 'qr', 'push' ), true ) ) {
			$mode = $this->enable_qr ? 'qr' : 'push';
		}

		$phone = '';
		if ( 'push' === $mode ) {
			// phpcs:ignore WordPress.Security.NonceVerification.Missing
			$raw_phone = isset( $_POST['pulsopay_phone'] ) ? sanitize_text_field( wp_unslash( $_POST['pulsopay_phone'] ) ) : '';
			$phone     = (string) preg_replace( '/\D+/', '', $raw_phone );
		}

		$charge = $this->create_aws_charge( $order, $mode, $phone );
		if ( is_wp_error( $charge ) ) {
			wc_add_notice( $charge->get_error_message(), 'error' );
			return array( 'result' => 'failure' );
		}

		return array(
			'result'   => 'success',
			'redirect' => $order->get_checkout_payment_url( true ),
		);
	}

	/**
	 * Empty WooCommerce cart only once the order is confirmed as paid on the thank-you page.
	 *
	 * @param int $order_id WooCommerce order ID.
	 */
	public function maybe_empty_cart_on_thankyou( $order_id ) {
		$order = wc_get_order( $order_id );
		if ( $order && $order->is_paid() && function_exists( 'WC' ) && WC()->cart ) {
			WC()->cart->empty_cart();
		}
	}

	/**
	 * Render the CoDi QR / Push receipt page with 10-minute timer and polling.
	 *
	 * @param int $order_id WooCommerce order ID.
	 */
	public function render_receipt_page( $order_id ) {
		$order = wc_get_order( $order_id );
		if ( ! $order ) {
			return;
		}

		if ( $order->is_paid() ) {
			printf(
				'<div class="pulsopay-receipt-card"><p>%s</p></div>',
				esc_html__( 'Esta orden ya fue pagada.', 'pulsopay-woocommerce' )
			);
			return;
		}

		$pey_reference = (string) $order->get_meta( '_pulsopay_pey_reference' );
		$charge_type   = (string) $order->get_meta( '_pulsopay_charge_type' );
		$qr_data       = (string) $order->get_meta( '_pulsopay_qr_data' );
		$deep_link     = (string) $order->get_meta( '_pulsopay_deep_link' );
		$expires_at    = (int) $order->get_meta( '_pulsopay_expires_at' );

		if ( '' === $pey_reference ) {
			$charge = $this->create_aws_charge( $order, $this->enable_qr ? 'qr' : 'push' );
			if ( is_wp_error( $charge ) ) {
				printf(
					'<div class="woocommerce-error">%s</div>',
					esc_html( $charge->get_error_message() )
				);
				return;
			}
			$pey_reference = (string) $order->get_meta( '_pulsopay_pey_reference' );
			$charge_type   = (string) $order->get_meta( '_pulsopay_charge_type' );
			$qr_data       = (string) $order->get_meta( '_pulsopay_qr_data' );
			$deep_link     = (string) $order->get_meta( '_pulsopay_deep_link' );
			$expires_at    = (int) $order->get_meta( '_pulsopay_expires_at' );
		}

		wp_enqueue_style(
			'pulsopay-checkout',
			PULSOPAY_PLUGIN_URL . 'assets/css/pulsopay-checkout.css',
			array(),
			PULSOPAY_VERSION
		);
		$local_qr_js = PULSOPAY_PLUGIN_DIR . 'assets/js/qrcode.min.js';
		$qr_js_url   = file_exists( $local_qr_js )
			? PULSOPAY_PLUGIN_URL . 'assets/js/qrcode.min.js'
			: 'https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js';

		wp_enqueue_script(
			'pulsopay-qrcodejs',
			$qr_js_url,
			array(),
			'1.0.0',
			true
		);
		wp_enqueue_script(
			'pulsopay-codi-polling',
			PULSOPAY_PLUGIN_URL . 'assets/js/codi-polling.js',
			array( 'pulsopay-qrcodejs' ),
			PULSOPAY_VERSION,
			true
		);
		wp_localize_script(
			'pulsopay-codi-polling',
			'pulsoPayConfig',
			array(
				'reference'      => $pey_reference,
				'statusEndpoint' => $this->aws_api_url . '/charges/' . rawurlencode( $pey_reference ),
				'expiresAt'      => $expires_at,
				'qrData'         => $qr_data,
				'thankYouUrl'    => $this->get_return_url( $order ),
				'ajaxUrl'        => admin_url( 'admin-ajax.php' ),
				'nonce'          => wp_create_nonce( 'pulsopay_receipt_action' ),
				'orderId'        => $order->get_id(),
				'orderKey'       => $order->get_order_key(),
				'demoMode'       => $this->demo_mode && ! empty( $this->demo_secret ),
			)
		);
		?>
		<div class="pulsopay-receipt-card">
			<div class="pulsopay-receipt-header">
				<div class="pulsopay-brand">
					<img src="<?php echo esc_url( PULSOPAY_PLUGIN_URL . 'assets/img/pulsopay-icon.svg' ); ?>" alt="PulsoPay" width="28" height="28" />
					<h3 class="pulsopay-receipt-title"><?php esc_html_e( 'Paga con CoDi® vía PEY', 'pulsopay-woocommerce' ); ?></h3>
				</div>
				<span id="pulsopay-status-badge" class="pulsopay-badge pulsopay-badge--pending">PENDIENTE</span>
			</div>

			<div class="pulsopay-amount">
				<?php echo wp_kses_post( $order->get_formatted_order_total() ); ?>
			</div>
			<div class="pulsopay-reference">
				<?php
				printf(
					/* translators: %s: PEY reference ID */
					esc_html__( 'Referencia: %s', 'pulsopay-woocommerce' ),
					esc_html( $pey_reference )
				);
				?>
			</div>

			<?php if ( 'push' === $charge_type ) : ?>
				<div class="pulsopay-qr-box">
					<p><?php esc_html_e( 'Enviamos una notificación Push CoDi® a tu celular. Abre la app de tu banco y autoriza el pago.', 'pulsopay-woocommerce' ); ?></p>
				</div>
			<?php elseif ( '' !== $qr_data ) : ?>
				<div class="pulsopay-qr-box">
					<?php if ( 1 === preg_match( '/^data:image\/(png|jpeg|jpg|webp);base64,[A-Za-z0-9+\/=]+$/', $qr_data ) ) : ?>
						<img src="<?php echo esc_attr( $qr_data ); ?>" alt="<?php esc_attr_e( 'Código QR CoDi®', 'pulsopay-woocommerce' ); ?>" />
					<?php elseif ( 0 === strpos( $qr_data, 'https://' ) ) : ?>
						<img src="<?php echo esc_url( $qr_data ); ?>" alt="<?php esc_attr_e( 'Código QR CoDi®', 'pulsopay-woocommerce' ); ?>" />
					<?php else : ?>
						<div id="pulsopay-qr-canvas" class="pulsopay-qr-canvas" aria-label="<?php esc_attr_e( 'Código QR CoDi®', 'pulsopay-woocommerce' ); ?>"></div>
					<?php endif; ?>
				</div>
				<ol class="pulsopay-steps">
					<li><?php esc_html_e( 'Abre la app de tu banco en tu celular.', 'pulsopay-woocommerce' ); ?></li>
					<li><?php esc_html_e( 'Entra a CoDi® / Pagar con QR y escanea este código.', 'pulsopay-woocommerce' ); ?></li>
					<li><?php esc_html_e( 'Autoriza el pago; esta página se actualizará sola en segundos.', 'pulsopay-woocommerce' ); ?></li>
				</ol>
			<?php endif; ?>

			<div class="pulsopay-timer-box">
				<?php esc_html_e( 'Tiempo restante para pagar:', 'pulsopay-woocommerce' ); ?>
				<span id="pulsopay-countdown" class="pulsopay-timer-value">10:00</span>
			</div>

			<div class="pulsopay-actions">
				<?php if ( '' !== $deep_link ) : ?>
					<a class="pulsopay-btn pulsopay-btn--primary" href="<?php echo esc_url( $deep_link ); ?>">
						<?php esc_html_e( 'Abrir app bancaria (CoDi®)', 'pulsopay-woocommerce' ); ?>
					</a>
				<?php endif; ?>

				<div id="pulsopay-reissue-wrap" style="<?php echo ( 'push' === $charge_type ) ? 'display:block;' : 'display:none;'; ?>">
					<button type="button" id="pulsopay-reissue-btn" class="pulsopay-btn pulsopay-btn--secondary">
						<?php
						echo ( 'push' === $charge_type )
							? esc_html__( 'Reenviar notificación Push CoDi®', 'pulsopay-woocommerce' )
							: esc_html__( 'Generar nuevo cobro CoDi', 'pulsopay-woocommerce' );
						?>
					</button>
				</div>

				<?php if ( $this->demo_mode && ! empty( $this->demo_secret ) ) : ?>
					<button type="button" id="pulsopay-demo-btn" class="pulsopay-btn pulsopay-btn--demo">
						<?php esc_html_e( 'Simular Pago CoDi', 'pulsopay-woocommerce' ); ?>
					</button>
				<?php endif; ?>
			</div>

			<p id="pulsopay-status-message" class="pulsopay-status-message">
				<?php esc_html_e( 'Esperando confirmación de tu banco...', 'pulsopay-woocommerce' ); ?>
			</p>
		</div>
		<?php
	}

	/**
	 * Validate nonce and order ownership for receipt AJAX actions.
	 *
	 * @return WC_Order|null
	 */
	protected function get_verified_ajax_order(): ?WC_Order {
		check_ajax_referer( 'pulsopay_receipt_action', 'nonce' );

		$order_id  = isset( $_POST['order_id'] ) ? absint( $_POST['order_id'] ) : 0;
		$order_key = isset( $_POST['order_key'] ) ? sanitize_text_field( wp_unslash( $_POST['order_key'] ) ) : '';
		$order     = $order_id ? wc_get_order( $order_id ) : false;

		if ( ! $order || ! hash_equals( $order->get_order_key(), $order_key ) ) {
			wp_send_json_error( array( 'message' => __( 'Orden inválida o no autorizada.', 'pulsopay-woocommerce' ) ), 403 );
			return null;
		}

		return $order;
	}

	/**
	 * AJAX handler to regenerate an expired CoDi charge.
	 */
	public function ajax_reissue_charge() {
		$order = $this->get_verified_ajax_order();
		if ( ! $order ) {
			return;
		}

		if ( $order->is_paid() ) {
			wp_send_json_success( array( 'status' => 'PAID' ) );
			return;
		}

		$mode  = (string) $order->get_meta( '_pulsopay_charge_type' );
		$mode  = in_array( $mode, array( 'qr', 'push' ), true ) ? $mode : ( $this->enable_qr ? 'qr' : 'push' );
		$phone = (string) $order->get_meta( '_pulsopay_phone' );

		$charge = $this->create_aws_charge( $order, $mode, $phone );
		if ( is_wp_error( $charge ) ) {
			wp_send_json_error( array( 'message' => $charge->get_error_message() ), 502 );
			return;
		}

		wp_send_json_success( array( 'pey_reference' => $charge['pey_reference'] ?? '' ) );
	}

	/**
	 * AJAX handler to trigger POST /dev/simulate-webhook when demo_mode is active.
	 */
	public function ajax_simulate_payment() {
		$order = $this->get_verified_ajax_order();
		if ( ! $order ) {
			return;
		}

		if ( ! $this->demo_mode || empty( $this->demo_secret ) ) {
			wp_send_json_error( array( 'message' => __( 'El modo demo no está habilitado.', 'pulsopay-woocommerce' ) ), 403 );
			return;
		}

		$pey_reference = (string) $order->get_meta( '_pulsopay_pey_reference' );
		if ( '' === $pey_reference ) {
			wp_send_json_error( array( 'message' => __( 'No hay referencia CoDi® activa.', 'pulsopay-woocommerce' ) ), 400 );
			return;
		}

		$endpoint = $this->aws_api_url . '/dev/simulate-webhook';
		$logger   = function_exists( 'wc_get_logger' ) ? wc_get_logger() : null;

		$response = wp_remote_post(
			$endpoint,
			array(
				'timeout' => 15,
				'headers' => array(
					'Content-Type'  => 'application/json',
					'X-Demo-Secret' => $this->demo_secret,
				),
				'body'    => wp_json_encode(
					array(
						'pey_reference' => $pey_reference,
					)
				),
			)
		);

		if ( is_wp_error( $response ) ) {
			if ( $logger ) {
				$logger->error(
					sprintf( 'PulsoPay simulate WP_Error calling %s: %s', $endpoint, $response->get_error_message() ),
					array( 'source' => 'pulsopay-codi' )
				);
			}
			wp_send_json_error(
				array( 'message' => __( 'No fue posible simular el pago en este momento. Intenta de nuevo.', 'pulsopay-woocommerce' ) ),
				502
			);
			return;
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$raw_body    = wp_remote_retrieve_body( $response );

		if ( $status_code < 200 || $status_code >= 300 ) {
			if ( $logger ) {
				$logger->error(
					sprintf( 'PulsoPay simulate HTTP %d from %s | Body: %s', $status_code, $endpoint, $raw_body ),
					array( 'source' => 'pulsopay-codi' )
				);
			}
			wp_send_json_error(
				array( 'message' => __( 'No fue posible simular el pago en este momento. Intenta de nuevo.', 'pulsopay-woocommerce' ) ),
				$status_code
			);
			return;
		}

		wp_send_json_success( array( 'simulated' => true ) );
	}

	/**
	 * Handle signed payment confirmation callbacks from AWS Lambda (woocommerce_api_pey_codi_webhook).
	 */
	public function handle_aws_webhook() {
		if ( '' === $this->shared_secret ) {
			wp_send_json( array( 'error' => 'Shared secret not configured' ), 500 );
			return;
		}

		$raw_body = (string) file_get_contents( 'php://input' );
		// phpcs:ignore WordPress.Security.ValidatedSanitizedInput.InputNotSanitized
		$timestamp = isset( $_SERVER['HTTP_X_PULSOPAY_TIMESTAMP'] ) ? sanitize_text_field( wp_unslash( $_SERVER['HTTP_X_PULSOPAY_TIMESTAMP'] ) ) : '';
		// phpcs:ignore WordPress.Security.ValidatedSanitizedInput.InputNotSanitized
		$signature = isset( $_SERVER['HTTP_X_PULSOPAY_SIGNATURE'] ) ? sanitize_text_field( wp_unslash( $_SERVER['HTTP_X_PULSOPAY_SIGNATURE'] ) ) : '';

		if ( '' === $raw_body || '' === $timestamp || '' === $signature || ! ctype_digit( $timestamp ) ) {
			wp_send_json( array( 'error' => 'Missing or invalid signature headers' ), 401 );
			return;
		}

		if ( abs( time() - (int) $timestamp ) > 300 ) {
			wp_send_json( array( 'error' => 'Webhook timestamp outside tolerance window' ), 401 );
			return;
		}

		$expected_signature = hash_hmac( 'sha256', $timestamp . '.' . $raw_body, $this->shared_secret );
		if ( ! hash_equals( $expected_signature, strtolower( $signature ) ) ) {
			wp_send_json( array( 'error' => 'Invalid HMAC signature' ), 401 );
			return;
		}

		$data = json_decode( $raw_body, true );
		if ( ! is_array( $data ) || empty( $data['order_id'] ) ) {
			wp_send_json( array( 'error' => 'Invalid JSON payload' ), 400 );
			return;
		}

		$order = wc_get_order( absint( $data['order_id'] ) );
		if ( ! $order ) {
			wp_send_json( array( 'error' => 'Order not found' ), 404 );
			return;
		}

		if ( $order->is_paid() ) {
			wp_send_json(
				array(
					'status'     => 'already_paid',
					'order_id'   => $order->get_id(),
					'idempotent' => true,
				),
				200
			);
			return;
		}

		$status        = isset( $data['status'] ) ? sanitize_text_field( (string) $data['status'] ) : '';
		$pey_reference = isset( $data['pey_reference'] ) ? sanitize_text_field( (string) $data['pey_reference'] ) : '';
		$webhook_store = isset( $data['store_id'] ) ? sanitize_text_field( (string) $data['store_id'] ) : '';

		if ( 'PAID' !== $status ) {
			wp_send_json( array( 'status' => 'ignored' ), 200 );
			return;
		}

		$expected_store = $this->store_id ?: $this->get_default_store_id();
		if ( '' !== $webhook_store && $webhook_store !== $expected_store ) {
			wp_send_json( array( 'error' => 'Store ID mismatch' ), 403 );
			return;
		}

		$expected_ref = (string) $order->get_meta( '_pulsopay_pey_reference' );
		if ( '' === $pey_reference || ( '' !== $expected_ref && ! hash_equals( $expected_ref, $pey_reference ) ) ) {
			wp_send_json( array( 'error' => 'Charge reference mismatch' ), 400 );
			return;
		}

		if ( isset( $data['amount_cents'] ) ) {
			$expected_cents = (int) round( (float) $order->get_total() * 100 );
			if ( absint( $data['amount_cents'] ) !== $expected_cents ) {
				wp_send_json( array( 'error' => 'Order amount mismatch' ), 400 );
				return;
			}
		}

		$order->payment_complete( $pey_reference );
		$order->add_order_note(
			sprintf(
				/* translators: %s: PEY reference ID */
				__( 'Pago CoDi® confirmado vía PEY (webhook AWS). Referencia: %s', 'pulsopay-woocommerce' ),
				$pey_reference
			)
		);
		$order->save();

		wp_send_json(
			array(
				'status'        => 'PAID',
				'order_id'      => $order->get_id(),
				'pey_reference' => $pey_reference,
			),
			200
		);
	}
}
