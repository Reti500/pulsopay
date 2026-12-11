<?php
/**
 * PulsoPay Setup Wizard and Cloud License Panel.
 *
 * @package PulsoPay
 */

defined( 'ABSPATH' ) || exit;

/**
 * Class PulsoPay_Wizard
 */
class PulsoPay_Wizard {

	/**
	 * Managed PulsoPay Cloud API Gateway base URL.
	 */
	const CLOUD_API_URL = 'https://baffg30si5.execute-api.us-east-1.amazonaws.com';

	/**
	 * Register admin menu, notices, scripts, and AJAX endpoints.
	 */
	public static function init() {
		add_action( 'admin_menu', array( __CLASS__, 'register_menu' ) );
		add_action( 'admin_notices', array( __CLASS__, 'maybe_show_setup_notice' ) );
		add_action( 'admin_enqueue_scripts', array( __CLASS__, 'enqueue_assets' ) );
		add_action( 'wp_ajax_pulsopay_wizard_save_self_hosted', array( __CLASS__, 'ajax_save_self_hosted' ) );
		add_action( 'wp_ajax_pulsopay_wizard_subscribe_cloud', array( __CLASS__, 'ajax_subscribe_cloud' ) );
		add_action( 'wp_ajax_pulsopay_wizard_check_activation', array( __CLASS__, 'ajax_check_activation' ) );
		add_action( 'wp_ajax_pulsopay_wizard_save_pey', array( __CLASS__, 'ajax_save_pey' ) );
	}

	/**
	 * Add submenu under WooCommerce -> PulsoPay Setup.
	 */
	public static function register_menu() {
		add_submenu_page(
			'woocommerce',
			__( 'PulsoPay Setup & Licencia', 'pulsopay-woocommerce' ),
			__( 'PulsoPay Setup', 'pulsopay-woocommerce' ),
			'manage_woocommerce',
			'pulsopay-setup',
			array( __CLASS__, 'render_page' )
		);
	}

	/**
	 * Show setup CTA notice when PulsoPay is not yet configured.
	 */
	public static function maybe_show_setup_notice() {
		if ( ! current_user_can( 'manage_woocommerce' ) ) {
			return;
		}
		$screen = function_exists( 'get_current_screen' ) ? get_current_screen() : null;
		if ( $screen && 'woocommerce_page_pulsopay-setup' === $screen->id ) {
			return;
		}

		$settings = get_option( 'woocommerce_pulsopay_codi_settings', array() );
		if ( ! empty( $settings['pey_api_key'] ) && ! empty( $settings['aws_api_url'] ) ) {
			return;
		}

		$wizard_url = admin_url( 'admin.php?page=pulsopay-setup' );
		printf(
			'<div class="notice notice-info is-dismissible"><p>%s <a class="button button-primary" style="margin-left:8px;" href="%s">%s</a></p></div>',
			esc_html__( 'Bienvenido a PulsoPay: configura pagos con CoDi® (0% comisión) en 3 pasos.', 'pulsopay-woocommerce' ),
			esc_url( $wizard_url ),
			esc_html__( 'Abrir Wizard de PulsoPay', 'pulsopay-woocommerce' )
		);
	}

	/**
	 * Enqueue Wizard JS and QR library strictly on the PulsoPay Setup admin screen.
	 *
	 * @param string $hook_suffix Current admin hook suffix.
	 */
	public static function enqueue_assets( string $hook_suffix ) {
		if ( 'woocommerce_page_pulsopay-setup' !== $hook_suffix ) {
			return;
		}

		$local_qr_js = PULSOPAY_PLUGIN_DIR . 'assets/js/qrcode.min.js';
		$qr_js_url   = file_exists( $local_qr_js )
			? PULSOPAY_PLUGIN_URL . 'assets/js/qrcode.min.js'
			: 'https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js';

		wp_enqueue_script(
			'pulsopay-wizard-qrcodejs',
			$qr_js_url,
			array(),
			'1.0.0',
			true
		);
		wp_enqueue_script(
			'pulsopay-wizard-js',
			PULSOPAY_PLUGIN_URL . 'assets/js/pulsopay-wizard.js',
			array( 'pulsopay-wizard-qrcodejs' ),
			PULSOPAY_VERSION,
			true
		);
		wp_localize_script(
			'pulsopay-wizard-js',
			'pulsoPayWizardCfg',
			array(
				'ajaxUrl'     => admin_url( 'admin-ajax.php' ),
				'nonce'       => wp_create_nonce( 'pulsopay_wizard_action' ),
				'settingsUrl' => admin_url( 'admin.php?page=wc-settings&tab=checkout&section=pulsopay_codi' ),
			)
		);
	}

	/**
	 * Resolve default store_id from home_url host.
	 *
	 * @return string
	 */
	protected static function default_store_id(): string {
		$host = wp_parse_url( home_url(), PHP_URL_HOST );
		return $host ? sanitize_key( $host ) : 'default-store';
	}

	/**
	 * Render the 3-step Wizard + Mi Plan status card.
	 */
	public static function render_page() {
		if ( ! current_user_can( 'manage_woocommerce' ) ) {
			return;
		}

		$settings        = get_option( 'woocommerce_pulsopay_codi_settings', array() );
		$settings        = is_array( $settings ) ? $settings : array();
		$store_id        = ! empty( $settings['store_id'] ) ? (string) $settings['store_id'] : self::default_store_id();
		$aws_api_url     = isset( $settings['aws_api_url'] ) ? (string) $settings['aws_api_url'] : '';
		$license_plan    = get_option( 'pulsopay_license_plan', '' );
		$license_expires = (int) get_option( 'pulsopay_license_expires_at', 0 );
		$is_cloud_active = ( '' !== $license_plan && $license_expires > time() );
		$days_left       = $is_cloud_active ? (int) ceil( ( $license_expires - time() ) / 86400 ) : 0;
		?>
		<div class="wrap" style="max-width:860px;">
			<h1><?php esc_html_e( 'PulsoPay — Asistente de Activación y Licencia', 'pulsopay-woocommerce' ); ?></h1>

			<div style="background:#fff; border:1px solid #dcdcde; border-radius:10px; padding:18px 22px; margin:16px 0;">
				<h2 style="margin-top:0;"><?php esc_html_e( 'Mi Plan Actual', 'pulsopay-woocommerce' ); ?></h2>
				<?php if ( $is_cloud_active ) : ?>
					<p style="color:#047857; font-weight:600;">
						<?php
						printf(
							/* translators: 1: plan name, 2: remaining days */
							esc_html__( 'ACTIVA — PulsoPay Cloud (%1$s) · %2$d días restantes · Store ID: %3$s', 'pulsopay-woocommerce' ),
							esc_html( $license_plan ),
							$days_left,
							esc_html( $store_id )
						);
						?>
					</p>
				<?php elseif ( '' !== $aws_api_url ) : ?>
					<p style="color:#1d4ed8; font-weight:600;">
						<?php
						printf(
							/* translators: %s: store ID */
							esc_html__( 'ACTIVA — Modalidad Self-Hosted (AWS Propio / MIT) · Store ID: %s', 'pulsopay-woocommerce' ),
							esc_html( $store_id )
						);
						?>
					</p>
				<?php else : ?>
					<p style="color:#64748b;"><?php esc_html_e( 'Pendiente de activar. Completa el asistente de abajo en menos de 2 minutos.', 'pulsopay-woocommerce' ); ?></p>
				<?php endif; ?>
			</div>

			<div id="pulsopay-wizard-app" style="background:#fff; border:1px solid #dcdcde; border-radius:10px; padding:22px;">
				<div id="pp-wiz-step-1">
					<h2 style="margin-top:0;"><?php esc_html_e( 'Paso 1: Elige cómo operar PulsoPay', 'pulsopay-woocommerce' ); ?></h2>
					<div style="display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:14px;">
						<div style="border:2px solid #059669; border-radius:10px; padding:18px; background:#ecfdf5;">
							<h3 style="margin-top:0; color:#065f46;"><?php esc_html_e( 'PulsoPay Cloud (Plug & Play)', 'pulsopay-woocommerce' ); ?></h3>
							<p><?php esc_html_e( 'Usa nuestra infraestructura AWS administrada lista para operar con 0% comisión por venta.', 'pulsopay-woocommerce' ); ?></p>
							<p>
								<label for="pp-wiz-plan"><strong><?php esc_html_e( 'Plan:', 'pulsopay-woocommerce' ); ?></strong></label><br />
								<select id="pp-wiz-plan" style="width:100%; margin-top:4px;">
									<option value="cloud_monthly"><?php esc_html_e( 'Mensual — Activación vía CoDi®', 'pulsopay-woocommerce' ); ?></option>
									<option value="cloud_yearly"><?php esc_html_e( 'Anual — Activación vía CoDi®', 'pulsopay-woocommerce' ); ?></option>
								</select>
							</p>
							<p>
								<label for="pp-wiz-pay-mode"><strong><?php esc_html_e( 'Pagar activación con:', 'pulsopay-woocommerce' ); ?></strong></label><br />
								<select id="pp-wiz-pay-mode" style="width:100%; margin-top:4px;">
									<option value="qr"><?php esc_html_e( 'Código QR CoDi®', 'pulsopay-woocommerce' ); ?></option>
									<option value="push"><?php esc_html_e( 'Notificación Push (10 dígitos)', 'pulsopay-woocommerce' ); ?></option>
								</select>
							</p>
							<p id="pp-wiz-phone-row" style="display:none;">
								<label for="pp-wiz-phone"><?php esc_html_e( 'Celular (10 dígitos):', 'pulsopay-woocommerce' ); ?></label><br />
								<input type="tel" id="pp-wiz-phone" maxlength="10" placeholder="5512345678" style="width:100%;" />
							</p>
							<button type="button" id="pp-wiz-start-cloud" class="button button-primary button-large">
								<?php esc_html_e( 'Activar PulsoPay Cloud con CoDi®', 'pulsopay-woocommerce' ); ?>
							</button>
						</div>

						<div style="border:1px solid #cbd5e1; border-radius:10px; padding:18px; background:#f8fafc;">
							<h3 style="margin-top:0;"><?php esc_html_e( 'Self-Hosted (Gratis / MIT)', 'pulsopay-woocommerce' ); ?></h3>
							<p><?php esc_html_e( 'Si desplegaste tu propio stack AWS CDK, conecta tu URL y secreto aquí:', 'pulsopay-woocommerce' ); ?></p>
							<p>
								<label for="pp-wiz-sh-url"><?php esc_html_e( 'URL del API Gateway (AWS):', 'pulsopay-woocommerce' ); ?></label><br />
								<input type="url" id="pp-wiz-sh-url" class="regular-text" style="width:100%;" placeholder="https://xxxx.execute-api.us-east-1.amazonaws.com" />
							</p>
							<p>
								<label for="pp-wiz-sh-secret"><?php esc_html_e( 'Secreto Compartido HMAC (WC_SHARED_SECRET):', 'pulsopay-woocommerce' ); ?></label><br />
								<input type="password" id="pp-wiz-sh-secret" class="regular-text" style="width:100%;" />
							</p>
							<button type="button" id="pp-wiz-save-sh" class="button button-secondary button-large">
								<?php esc_html_e( 'Guardar Self-Hosted y continuar', 'pulsopay-woocommerce' ); ?>
							</button>
						</div>
					</div>
				</div>

				<div id="pp-wiz-step-2" style="display:none; text-align:center;">
					<div style="display:flex; align-items:center; justify-content:center; gap:12px; margin-bottom:8px;">
						<h2 style="margin:0;"><?php esc_html_e( 'Paso 2: Paga tu activación con CoDi®', 'pulsopay-woocommerce' ); ?></h2>
						<span id="pp-wiz-badge" style="display:inline-block; padding:4px 12px; border-radius:9999px; font-size:12px; font-weight:700; background:#fef3c7; color:#92400e;">PENDIENTE</span>
					</div>
					<p id="pp-wiz-charge-summary"></p>
					<div id="pp-wiz-qr" style="display:flex; justify-content:center; margin:16px auto;"></div>
					<p id="pp-wiz-push-msg" style="display:none; font-weight:600;">
						<?php esc_html_e( 'Notificación Push CoDi® enviada a tu celular. Autorízala en tu app bancaria.', 'pulsopay-woocommerce' ); ?>
					</p>
					<p style="margin:10px 0;">
						<?php esc_html_e( 'Tiempo restante para pagar:', 'pulsopay-woocommerce' ); ?>
						<strong id="pp-wiz-countdown">10:00</strong>
					</p>
					<p id="pp-wiz-poll-status"><?php esc_html_e( 'Esperando confirmación de pago CoDi®...', 'pulsopay-woocommerce' ); ?></p>
					<div style="display:flex; justify-content:center; gap:10px; margin-top:14px;">
						<button type="button" id="pp-wiz-back" class="button button-secondary">
							<?php esc_html_e( '← Volver a planes', 'pulsopay-woocommerce' ); ?>
						</button>
						<button type="button" id="pp-wiz-reissue" class="button button-primary" style="display:none;">
							<?php esc_html_e( 'Generar nuevo cobro CoDi®', 'pulsopay-woocommerce' ); ?>
						</button>
					</div>
				</div>

				<div id="pp-wiz-step-3" style="display:none;">
					<h2><?php esc_html_e( 'Paso 3: Conecta tu API Key de PEY y activa el Checkout', 'pulsopay-woocommerce' ); ?></h2>
					<p><?php esc_html_e( 'Tu tienda ya está conectada con AWS. Pega tu llave de pey.mx para empezar a recibir pagos en 0% comisión.', 'pulsopay-woocommerce' ); ?></p>
					<p>
						<label for="pp-wiz-pey-key"><strong><?php esc_html_e( 'PEY API Key:', 'pulsopay-woocommerce' ); ?></strong></label><br />
						<input type="password" id="pp-wiz-pey-key" class="regular-text" placeholder="sk_live_..." />
					</p>
					<button type="button" id="pp-wiz-finish" class="button button-primary button-large">
						<?php esc_html_e( 'Guardar y Activar PulsoPay en WooCommerce', 'pulsopay-woocommerce' ); ?>
					</button>
				</div>

				<p id="pp-wiz-feedback" style="margin-top:14px; font-weight:600;"></p>
			</div>
		</div>
		<?php
	}

	/**
	 * Guard AJAX requests for store admins.
	 */
	protected static function verify_admin_ajax() {
		check_ajax_referer( 'pulsopay_wizard_action', 'nonce' );
		if ( ! current_user_can( 'manage_woocommerce' ) ) {
			wp_send_json_error( array( 'message' => __( 'Permisos insuficientes.', 'pulsopay-woocommerce' ) ), 403 );
		}
	}

	/**
	 * AJAX: Save Self-Hosted AWS URL and HMAC secret.
	 */
	public static function ajax_save_self_hosted() {
		self::verify_admin_ajax();

		$aws_url = isset( $_POST['aws_api_url'] ) ? untrailingslashit( esc_url_raw( wp_unslash( $_POST['aws_api_url'] ) ) ) : '';
		$secret  = isset( $_POST['shared_secret'] ) ? sanitize_text_field( wp_unslash( $_POST['shared_secret'] ) ) : '';

		if ( '' === $aws_url || '' === $secret ) {
			wp_send_json_error( array( 'message' => __( 'Ingresa la URL del API Gateway y el Secreto Compartido.', 'pulsopay-woocommerce' ) ), 400 );
			return;
		}

		$settings                  = get_option( 'woocommerce_pulsopay_codi_settings', array() );
		$settings                  = is_array( $settings ) ? $settings : array();
		$settings['store_id']      = ! empty( $settings['store_id'] ) ? $settings['store_id'] : self::default_store_id();
		$settings['aws_api_url']   = $aws_url;
		$settings['shared_secret'] = $secret;
		update_option( 'woocommerce_pulsopay_codi_settings', $settings );

		wp_send_json_success( array( 'saved' => true ) );
	}

	/**
	 * AJAX: Create a PulsoPay Cloud subscription CoDi charge in AWS.
	 */
	public static function ajax_subscribe_cloud() {
		self::verify_admin_ajax();

		$plan  = isset( $_POST['plan'] ) ? sanitize_text_field( wp_unslash( $_POST['plan'] ) ) : 'cloud_monthly';
		$mode  = isset( $_POST['type'] ) ? sanitize_text_field( wp_unslash( $_POST['type'] ) ) : 'qr';
		$phone = isset( $_POST['phone'] ) ? (string) preg_replace( '/\D+/', '', sanitize_text_field( wp_unslash( $_POST['phone'] ) ) ) : '';

		if ( 'push' === $mode && 10 !== strlen( $phone ) ) {
			wp_send_json_error( array( 'message' => __( 'Ingresa un celular válido de 10 dígitos.', 'pulsopay-woocommerce' ) ), 400 );
			return;
		}

		$settings = get_option( 'woocommerce_pulsopay_codi_settings', array() );
		$settings = is_array( $settings ) ? $settings : array();
		$store_id = ! empty( $settings['store_id'] ) ? (string) $settings['store_id'] : self::default_store_id();

		$payload = array(
			'store_id' => $store_id,
			'site_url' => home_url( '/' ),
			'plan'     => $plan,
			'type'     => $mode,
		);
		if ( 'push' === $mode ) {
			$payload['phone'] = $phone;
		}

		$response = wp_remote_post(
			self::CLOUD_API_URL . '/tenants/subscribe',
			array(
				'timeout' => 15,
				'headers' => array(
					'Content-Type' => 'application/json',
					'Accept'       => 'application/json',
				),
				'body'    => wp_json_encode( $payload ),
			)
		);

		if ( is_wp_error( $response ) ) {
			wp_send_json_error( array( 'message' => __( 'No se pudo conectar con PulsoPay Cloud.', 'pulsopay-woocommerce' ) ), 502 );
			return;
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$data        = json_decode( wp_remote_retrieve_body( $response ), true );

		if ( $status_code < 200 || $status_code >= 300 || ! is_array( $data ) || empty( $data['pey_reference'] ) ) {
			wp_send_json_error( array( 'message' => __( 'No fue posible iniciar la activación CoDi® en este momento.', 'pulsopay-woocommerce' ) ), 502 );
			return;
		}

		wp_send_json_success( $data );
	}

	/**
	 * AJAX: Poll activation status and store isolated credentials once PAID.
	 */
	public static function ajax_check_activation() {
		self::verify_admin_ajax();

		$reference = isset( $_POST['reference'] ) ? sanitize_text_field( wp_unslash( $_POST['reference'] ) ) : '';
		if ( '' === $reference ) {
			wp_send_json_error( array( 'message' => __( 'Referencia requerida.', 'pulsopay-woocommerce' ) ), 400 );
			return;
		}

		$response = wp_remote_get(
			self::CLOUD_API_URL . '/tenants/activation/' . rawurlencode( $reference ),
			array(
				'timeout' => 10,
				'headers' => array( 'Accept' => 'application/json' ),
			)
		);

		if ( is_wp_error( $response ) ) {
			wp_send_json_error( array( 'message' => __( 'Error de conexión.', 'pulsopay-woocommerce' ) ), 502 );
			return;
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$data        = json_decode( wp_remote_retrieve_body( $response ), true );
		if ( 200 !== $status_code || ! is_array( $data ) ) {
			wp_send_json_error( array( 'message' => __( 'No se pudo verificar la activación.', 'pulsopay-woocommerce' ) ), 502 );
			return;
		}

		if ( isset( $data['status'] ) && 'PAID' === $data['status'] && ! empty( $data['wc_shared_secret'] ) ) {
			$settings                  = get_option( 'woocommerce_pulsopay_codi_settings', array() );
			$settings                  = is_array( $settings ) ? $settings : array();
			$settings['store_id']      = sanitize_text_field( (string) ( $data['store_id'] ?? self::default_store_id() ) );
			$settings['aws_api_url']   = self::CLOUD_API_URL;
			$settings['shared_secret'] = sanitize_text_field( (string) $data['wc_shared_secret'] );
			update_option( 'woocommerce_pulsopay_codi_settings', $settings );

			update_option( 'pulsopay_license_plan', sanitize_text_field( (string) ( $data['plan'] ?? 'cloud_monthly' ) ) );
			update_option( 'pulsopay_license_expires_at', absint( $data['license_expires_at'] ?? ( time() + 30 * 86400 ) ) );

			unset( $data['wc_shared_secret'] );
		}

		wp_send_json_success( $data );
	}

	/**
	 * AJAX: Save merchant PEY API Key and enable the PulsoPay gateway.
	 */
	public static function ajax_save_pey() {
		self::verify_admin_ajax();

		$pey_api_key = isset( $_POST['pey_api_key'] ) ? sanitize_text_field( wp_unslash( $_POST['pey_api_key'] ) ) : '';
		if ( '' === $pey_api_key ) {
			wp_send_json_error( array( 'message' => __( 'Ingresa tu PEY API Key.', 'pulsopay-woocommerce' ) ), 400 );
			return;
		}

		$settings                = get_option( 'woocommerce_pulsopay_codi_settings', array() );
		$settings                = is_array( $settings ) ? $settings : array();
		$settings['pey_api_key'] = $pey_api_key;
		$settings['enabled']     = 'yes';
		update_option( 'woocommerce_pulsopay_codi_settings', $settings );

		wp_send_json_success( array( 'enabled' => true ) );
	}
}

PulsoPay_Wizard::init();
