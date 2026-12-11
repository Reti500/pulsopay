<?php
/**
 * Universal [pulsopay] Shortcode and AJAX handlers.
 *
 * @package PulsoPay_WP
 */

defined( 'ABSPATH' ) || exit;

/**
 * Class PulsoPay_WP_Shortcode
 */
class PulsoPay_WP_Shortcode {

	/**
	 * Register shortcode and AJAX endpoints.
	 */
	public static function init() {
		add_shortcode( 'pulsopay', array( __CLASS__, 'render_shortcode' ) );
		add_action( 'rest_api_init', array( __CLASS__, 'register_rest_routes' ) );
		add_action( 'wp_ajax_pulsopay_wp_create_charge', array( __CLASS__, 'ajax_create_charge' ) );
		add_action( 'wp_ajax_nopriv_pulsopay_wp_create_charge', array( __CLASS__, 'ajax_create_charge' ) );
		add_action( 'wp_ajax_pulsopay_wp_simulate_payment', array( __CLASS__, 'ajax_simulate_payment' ) );
	}

	/**
	 * Register REST API webhook endpoint for AWS payment confirmations.
	 */
	public static function register_rest_routes() {
		register_rest_route(
			'pulsopay/v1',
			'/webhook',
			array(
				'methods'             => 'POST',
				'callback'            => array( __CLASS__, 'handle_rest_webhook' ),
				'permission_callback' => '__return_true',
			)
		);
	}

	/**
	 * Generate a server-side HMAC token binding amount_cents and concept.
	 *
	 * @param int    $amount_cents Amount in cents.
	 * @param string $concept      Payment concept.
	 * @return string
	 */
	protected static function sign_offer( int $amount_cents, string $concept ): string {
		return wp_hash( $amount_cents . '|' . $concept );
	}

	/**
	 * Render the [pulsopay] payment widget.
	 *
	 * @param array $atts Shortcode attributes.
	 * @return string
	 */
	public static function render_shortcode( $atts ): string {
		$atts = shortcode_atts(
			array(
				'amount'      => '0',
				'concept'     => __( 'Pago con CoDi®', 'pulsopay-wp' ),
				'button_text' => __( 'Pagar con CoDi®', 'pulsopay-wp' ),
			),
			$atts,
			'pulsopay'
		);

		$settings    = pulsopay_wp_get_settings();
		$amount_mxn  = (float) $atts['amount'];
		$amount_cents = (int) round( $amount_mxn * 100 );
		$concept     = sanitize_text_field( (string) $atts['concept'] );
		$button_text = sanitize_text_field( (string) $atts['button_text'] );

		if ( $amount_cents <= 0 ) {
			return '<p>' . esc_html__( 'PulsoPay: el atributo amount debe ser mayor a 0.', 'pulsopay-wp' ) . '</p>';
		}

		if ( empty( $settings['pey_api_key'] ) || empty( $settings['aws_api_url'] ) ) {
			return '<p>' . esc_html__( 'PulsoPay aún no está configurado en Ajustes > PulsoPay.', 'pulsopay-wp' ) . '</p>';
		}

		$enable_qr   = 'yes' === $settings['enable_qr'];
		$enable_push = 'yes' === $settings['enable_push'];
		if ( ! $enable_qr && ! $enable_push ) {
			return '';
		}

		wp_enqueue_style(
			'pulsopay-wp-style',
			PULSOPAY_WP_PLUGIN_URL . 'assets/css/pulsopay-wp.css',
			array(),
			PULSOPAY_WP_VERSION
		);
		$local_qr_js = PULSOPAY_WP_PLUGIN_DIR . 'assets/js/qrcode.min.js';
		$qr_js_url   = file_exists( $local_qr_js )
			? PULSOPAY_WP_PLUGIN_URL . 'assets/js/qrcode.min.js'
			: 'https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js';

		wp_enqueue_script(
			'pulsopay-wp-qrcodejs',
			$qr_js_url,
			array(),
			'1.0.0',
			true
		);
		wp_enqueue_script(
			'pulsopay-wp-script',
			PULSOPAY_WP_PLUGIN_URL . 'assets/js/pulsopay-wp.js',
			array( 'pulsopay-wp-qrcodejs' ),
			PULSOPAY_WP_VERSION,
			true
		);
		wp_localize_script(
			'pulsopay-wp-script',
			'pulsoPayWpGlobal',
			array(
				'ajaxUrl'  => admin_url( 'admin-ajax.php' ),
				'nonce'    => wp_create_nonce( 'pulsopay_wp_action' ),
				'demoMode' => ( 'yes' === $settings['demo_mode'] && ! empty( $settings['demo_secret'] ) && current_user_can( 'manage_options' ) ),
			)
		);

		$default_mode = $enable_qr ? 'qr' : 'push';
		$token        = self::sign_offer( $amount_cents, $concept );

		ob_start();
		?>
		<div
			class="pulsopay-wp-card"
			data-amount-cents="<?php echo esc_attr( (string) $amount_cents ); ?>"
			data-concept="<?php echo esc_attr( $concept ); ?>"
			data-token="<?php echo esc_attr( $token ); ?>"
			data-default-mode="<?php echo esc_attr( $default_mode ); ?>"
		>
			<div class="pulsopay-wp-header">
				<span class="pulsopay-wp-title"><?php echo esc_html( $concept ); ?></span>
				<span class="pulsopay-wp-badge" data-role="badge">CoDi®</span>
			</div>

			<div class="pulsopay-wp-amount">
				$<?php echo esc_html( number_format( $amount_cents / 100, 2 ) ); ?> MXN
			</div>

			<div data-role="setup-view">
				<?php if ( $enable_qr && $enable_push ) : ?>
					<div class="pulsopay-wp-modes">
						<label>
							<input type="radio" name="pulsopay_wp_mode_<?php echo esc_attr( substr( $token, 0, 8 ) ); ?>" value="qr" checked />
							<?php esc_html_e( 'Código QR CoDi®', 'pulsopay-wp' ); ?>
						</label>
						<label>
							<input type="radio" name="pulsopay_wp_mode_<?php echo esc_attr( substr( $token, 0, 8 ) ); ?>" value="push" />
							<?php esc_html_e( 'Notificación Push (10 dígitos)', 'pulsopay-wp' ); ?>
						</label>
					</div>
				<?php endif; ?>

				<?php if ( $enable_push ) : ?>
					<div class="pulsopay-wp-phone-wrap" data-role="phone-wrap" style="<?php echo ( 'push' === $default_mode ) ? '' : 'display:none;'; ?>">
						<input type="tel" data-role="phone-input" maxlength="10" inputmode="numeric" placeholder="5512345678" />
					</div>
				<?php endif; ?>

				<button type="button" class="pulsopay-wp-btn pulsopay-wp-btn--primary" data-role="start-btn">
					<?php echo esc_html( $button_text ); ?>
				</button>
			</div>

			<div data-role="charge-view" style="display:none;">
				<div class="pulsopay-wp-ref" data-role="reference"></div>
				<div class="pulsopay-wp-qr-box" data-role="qr-box">
					<div class="pulsopay-wp-qr-canvas" data-role="qr-canvas"></div>
				</div>
				<p class="pulsopay-wp-push-info" data-role="push-info" style="display:none;">
					<?php esc_html_e( 'Enviamos una notificación Push CoDi® a tu celular. Autorízala desde tu app bancaria.', 'pulsopay-wp' ); ?>
				</p>
				<div class="pulsopay-wp-timer">
					<?php esc_html_e( 'Tiempo restante:', 'pulsopay-wp' ); ?>
					<strong data-role="countdown">10:00</strong>
				</div>
				<div class="pulsopay-wp-actions">
					<a href="#" class="pulsopay-wp-btn pulsopay-wp-btn--primary" data-role="deeplink" style="display:none;">
						<?php esc_html_e( 'Abrir app bancaria (CoDi®)', 'pulsopay-wp' ); ?>
					</a>
					<button type="button" class="pulsopay-wp-btn pulsopay-wp-btn--secondary" data-role="reissue-btn" style="display:none;">
						<?php esc_html_e( 'Generar nuevo cobro CoDi', 'pulsopay-wp' ); ?>
					</button>
					<?php if ( 'yes' === $settings['demo_mode'] && ! empty( $settings['demo_secret'] ) && current_user_can( 'manage_options' ) ) : ?>
						<button type="button" class="pulsopay-wp-btn pulsopay-wp-btn--demo" data-role="demo-btn">
							<?php esc_html_e( 'Simular Pago CoDi', 'pulsopay-wp' ); ?>
						</button>
					<?php endif; ?>
				</div>
			</div>

			<p class="pulsopay-wp-message" data-role="message"></p>
		</div>
		<?php
		return (string) ob_get_clean();
	}

	/**
	 * AJAX handler: create a CoDi charge in AWS after verifying signed amount/concept.
	 */
	public static function ajax_create_charge() {
		check_ajax_referer( 'pulsopay_wp_action', 'nonce' );

		$amount_cents = isset( $_POST['amount_cents'] ) ? absint( $_POST['amount_cents'] ) : 0;
		$concept      = isset( $_POST['concept'] ) ? sanitize_text_field( wp_unslash( $_POST['concept'] ) ) : '';
		$token        = isset( $_POST['token'] ) ? sanitize_text_field( wp_unslash( $_POST['token'] ) ) : '';
		$mode         = isset( $_POST['mode'] ) ? sanitize_text_field( wp_unslash( $_POST['mode'] ) ) : 'qr';
		$raw_phone    = isset( $_POST['phone'] ) ? sanitize_text_field( wp_unslash( $_POST['phone'] ) ) : '';
		$phone        = (string) preg_replace( '/\D+/', '', $raw_phone );

		$expected_token = self::sign_offer( $amount_cents, $concept );
		if ( $amount_cents <= 0 || '' === $token || ! hash_equals( $expected_token, $token ) ) {
			wp_send_json_error( array( 'message' => __( 'Solicitud de cobro inválida.', 'pulsopay-wp' ) ), 403 );
			return;
		}

		$settings = pulsopay_wp_get_settings();
		if ( ! in_array( $mode, array( 'qr', 'push' ), true ) ) {
			$mode = ( 'yes' === $settings['enable_qr'] ) ? 'qr' : 'push';
		}

		if ( 'push' === $mode && 10 !== strlen( $phone ) ) {
			wp_send_json_error( array( 'message' => __( 'Ingresa un número celular válido de 10 dígitos.', 'pulsopay-wp' ) ), 400 );
			return;
		}

		$order_id = 'wp-' . time() . '-' . wp_rand( 100, 999 );
		$payload  = array(
			'store_id'        => $settings['store_id'],
			'order_id'        => $order_id,
			'amount_cents'    => $amount_cents,
			'type'            => $mode,
			'wc_callback_url' => rest_url( 'pulsopay/v1/webhook' ),
			'pey_api_key'     => $settings['pey_api_key'],
			'concept'         => $concept,
		);
		if ( 'push' === $mode ) {
			$payload['phone'] = $phone;
		}

		$endpoint  = untrailingslashit( $settings['aws_api_url'] ) . '/charges';
		$json_body = wp_json_encode( $payload );
		$timestamp = (string) time();
		$secret    = isset( $settings['shared_secret'] ) ? (string) $settings['shared_secret'] : '';
		$signature = hash_hmac( 'sha256', $timestamp . '.' . $json_body, $secret );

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
			error_log( 'PulsoPay WP create_charge error: ' . $response->get_error_message() );
			wp_send_json_error( array( 'message' => __( 'No fue posible generar el cobro CoDi® en este momento. Intenta de nuevo.', 'pulsopay-wp' ) ), 502 );
			return;
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$raw_body    = wp_remote_retrieve_body( $response );
		$data        = json_decode( $raw_body, true );

		if ( $status_code < 200 || $status_code >= 300 || ! is_array( $data ) || empty( $data['pey_reference'] ) ) {
			error_log( sprintf( 'PulsoPay WP HTTP %d from %s: %s', $status_code, $endpoint, $raw_body ) );
			wp_send_json_error( array( 'message' => __( 'No fue posible generar el cobro CoDi® en este momento. Intenta de nuevo.', 'pulsopay-wp' ) ), 502 );
			return;
		}

		$ref = sanitize_text_field( (string) $data['pey_reference'] );

		$payments = get_option( 'pulsopay_wp_payments', array() );
		if ( ! is_array( $payments ) ) {
			$payments = array();
		}
		$payments[ $ref ] = array(
			'pey_reference' => $ref,
			'order_id'      => $order_id,
			'concept'       => $concept,
			'amount_cents'  => $amount_cents,
			'mode'          => $mode,
			'status'        => 'PENDING',
			'created_at'    => time(),
			'paid_at'       => 0,
		);
		if ( count( $payments ) > 100 ) {
			$payments = array_slice( $payments, -100, 100, true );
		}
		update_option( 'pulsopay_wp_payments', $payments, false );

		wp_send_json_success(
			array(
				'pey_reference'  => $ref,
				'charge_type'    => $mode,
				'qr_data'        => ! empty( $data['qr_data'] ) ? (string) $data['qr_data'] : '',
				'deep_link'      => ! empty( $data['deep_link'] ) ? esc_url_raw( (string) $data['deep_link'] ) : '',
				'expires_at'     => isset( $data['expires_at'] ) ? absint( $data['expires_at'] ) : ( time() + 600 ),
				'statusEndpoint' => untrailingslashit( $settings['aws_api_url'] ) . '/charges/' . rawurlencode( $ref ),
			)
		);
	}

	/**
	 * AJAX handler: simulate a CoDi payment when Demo Mode is enabled.
	 */
	public static function ajax_simulate_payment() {
		check_ajax_referer( 'pulsopay_wp_action', 'nonce' );

		if ( ! current_user_can( 'manage_options' ) ) {
			wp_send_json_error( array( 'message' => __( 'No autorizado.', 'pulsopay-wp' ) ), 403 );
			return;
		}

		$settings = pulsopay_wp_get_settings();
		if ( 'yes' !== $settings['demo_mode'] || empty( $settings['demo_secret'] ) ) {
			wp_send_json_error( array( 'message' => __( 'El modo demo no está habilitado.', 'pulsopay-wp' ) ), 403 );
			return;
		}

		$pey_reference = isset( $_POST['pey_reference'] ) ? sanitize_text_field( wp_unslash( $_POST['pey_reference'] ) ) : '';
		if ( '' === $pey_reference ) {
			wp_send_json_error( array( 'message' => __( 'No hay referencia CoDi® activa.', 'pulsopay-wp' ) ), 400 );
			return;
		}

		$endpoint = untrailingslashit( $settings['aws_api_url'] ) . '/dev/simulate-webhook';
		$response = wp_remote_post(
			$endpoint,
			array(
				'timeout' => 15,
				'headers' => array(
					'Content-Type'  => 'application/json',
					'X-Demo-Secret' => $settings['demo_secret'],
				),
				'body'    => wp_json_encode( array( 'pey_reference' => $pey_reference ) ),
			)
		);

		if ( is_wp_error( $response ) ) {
			error_log( 'PulsoPay WP simulate error: ' . $response->get_error_message() );
			wp_send_json_error( array( 'message' => __( 'No fue posible simular el pago en este momento. Intenta de nuevo.', 'pulsopay-wp' ) ), 502 );
			return;
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		if ( $status_code < 200 || $status_code >= 300 ) {
			error_log( sprintf( 'PulsoPay WP simulate HTTP %d: %s', $status_code, wp_remote_retrieve_body( $response ) ) );
			wp_send_json_error( array( 'message' => __( 'No fue posible simular el pago en este momento. Intenta de nuevo.', 'pulsopay-wp' ) ), $status_code );
			return;
		}

		wp_send_json_success( array( 'simulated' => true ) );
	}

	/**
	 * Handle signed payment confirmation webhooks from AWS Lambda.
	 *
	 * @param WP_REST_Request $request Incoming REST request.
	 * @return WP_REST_Response
	 */
	public static function handle_rest_webhook( WP_REST_Request $request ): WP_REST_Response {
		$settings      = pulsopay_wp_get_settings();
		$shared_secret = isset( $settings['shared_secret'] ) ? (string) $settings['shared_secret'] : '';
		if ( '' === $shared_secret ) {
			return new WP_REST_Response( array( 'error' => 'Shared secret not configured' ), 500 );
		}

		$raw_body  = (string) $request->get_body();
		$timestamp = sanitize_text_field( (string) $request->get_header( 'x-pulsopay-timestamp' ) );
		$signature = sanitize_text_field( (string) $request->get_header( 'x-pulsopay-signature' ) );

		if ( '' === $raw_body || '' === $timestamp || '' === $signature || ! ctype_digit( $timestamp ) ) {
			return new WP_REST_Response( array( 'error' => 'Missing or invalid signature headers' ), 401 );
		}

		if ( abs( time() - (int) $timestamp ) > 300 ) {
			return new WP_REST_Response( array( 'error' => 'Webhook timestamp outside tolerance window' ), 401 );
		}

		$expected_signature = hash_hmac( 'sha256', $timestamp . '.' . $raw_body, $shared_secret );
		if ( ! hash_equals( $expected_signature, strtolower( $signature ) ) ) {
			return new WP_REST_Response( array( 'error' => 'Invalid HMAC signature' ), 401 );
		}

		$data = json_decode( $raw_body, true );
		if ( ! is_array( $data ) || empty( $data['pey_reference'] ) ) {
			return new WP_REST_Response( array( 'error' => 'Invalid JSON payload' ), 400 );
		}

		$status        = isset( $data['status'] ) ? sanitize_text_field( (string) $data['status'] ) : '';
		$pey_reference = sanitize_text_field( (string) $data['pey_reference'] );
		$webhook_store = isset( $data['store_id'] ) ? sanitize_text_field( (string) $data['store_id'] ) : '';

		$expected_store = ! empty( $settings['store_id'] ) ? (string) $settings['store_id'] : pulsopay_wp_default_store_id();
		if ( '' !== $webhook_store && $webhook_store !== $expected_store ) {
			return new WP_REST_Response( array( 'error' => 'Store ID mismatch' ), 403 );
		}

		if ( 'PAID' !== $status ) {
			return new WP_REST_Response( array( 'status' => 'ignored' ), 200 );
		}

		$payments = get_option( 'pulsopay_wp_payments', array() );
		if ( ! is_array( $payments ) || ! isset( $payments[ $pey_reference ] ) ) {
			return new WP_REST_Response( array( 'error' => 'Charge reference not found' ), 404 );
		}

		$record = $payments[ $pey_reference ];
		if ( isset( $record['status'] ) && 'PAID' === $record['status'] ) {
			return new WP_REST_Response(
				array(
					'status'        => 'already_paid',
					'pey_reference' => $pey_reference,
					'idempotent'    => true,
				),
				200
			);
		}

		if ( isset( $data['amount_cents'], $record['amount_cents'] ) && absint( $data['amount_cents'] ) !== absint( $record['amount_cents'] ) ) {
			return new WP_REST_Response( array( 'error' => 'Charge amount mismatch' ), 400 );
		}

		$record['status']  = 'PAID';
		$record['paid_at'] = time();
		$payments[ $pey_reference ] = $record;
		update_option( 'pulsopay_wp_payments', $payments, false );

		/**
		 * Fires when a standalone [pulsopay] payment is confirmed via signed AWS webhook.
		 *
		 * @param array $record  Local payment record.
		 * @param array $data    Decoded webhook payload.
		 */
		do_action( 'pulsopay_wp_payment_completed', $record, $data );

		return new WP_REST_Response(
			array(
				'status'        => 'paid',
				'pey_reference' => $pey_reference,
			),
			200
		);
	}
}

PulsoPay_WP_Shortcode::init();
