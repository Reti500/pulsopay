<?php
/**
 * PulsoPay Universal WordPress Dashboard Widget.
 *
 * @package PulsoPay_WP
 */

defined( 'ABSPATH' ) || exit;

/**
 * Class PulsoPay_WP_Dashboard_Widget
 */
class PulsoPay_WP_Dashboard_Widget {

	/**
	 * Transient cache key prefix.
	 */
	const TRANSIENT_KEY = 'pulsopay_wp_savings_metrics_';

	/**
	 * Register WordPress dashboard hook.
	 */
	public static function init() {
		add_action( 'wp_dashboard_setup', array( __CLASS__, 'register_widget' ) );
	}

	/**
	 * Register the savings widget for site administrators.
	 */
	public static function register_widget() {
		if ( ! current_user_can( 'manage_options' ) ) {
			return;
		}

		wp_add_dashboard_widget(
			'pulsopay_wp_savings_widget',
			__( 'PulsoPay — Ahorro en Comisiones (CoDi®)', 'pulsopay-wp' ),
			array( __CLASS__, 'render_widget' )
		);
	}

	/**
	 * Fetch savings metrics from AWS API Gateway with 30-second transient cache.
	 *
	 * @param string $aws_api_url Base AWS API URL.
	 * @param string $store_id    Store identifier.
	 * @param bool   $force       Whether to bypass cache.
	 * @return array|WP_Error
	 */
	protected static function fetch_metrics( string $aws_api_url, string $store_id, string $shared_secret, bool $force = false ) {
		$cache_key = self::TRANSIENT_KEY . md5( $aws_api_url . '|' . $store_id );
		if ( ! $force ) {
			$cached = get_transient( $cache_key );
			if ( is_array( $cached ) ) {
				return $cached;
			}
		}

		$endpoint = add_query_arg(
			array( 'store_id' => $store_id ),
			untrailingslashit( $aws_api_url ) . '/metrics/savings'
		);

		$timestamp = (string) time();
		$signature = hash_hmac( 'sha256', $timestamp . '.GET:/metrics/savings:' . $store_id, $shared_secret );

		$response = wp_remote_get(
			$endpoint,
			array(
				'timeout' => 10,
				'headers' => array(
					'Accept'               => 'application/json',
					'X-PulsoPay-Timestamp' => $timestamp,
					'X-PulsoPay-Signature' => $signature,
				),
			)
		);

		if ( is_wp_error( $response ) ) {
			error_log( 'PulsoPay WP widget error: ' . $response->get_error_message() );
			return new WP_Error(
				'pulsopay_wp_metrics_error',
				__( 'No se pudieron consultar las métricas de ahorro en este momento.', 'pulsopay-wp' )
			);
		}

		$status_code = (int) wp_remote_retrieve_response_code( $response );
		$data        = json_decode( wp_remote_retrieve_body( $response ), true );

		if ( 200 !== $status_code || ! is_array( $data ) ) {
			error_log( sprintf( 'PulsoPay WP widget HTTP %d', $status_code ) );
			return new WP_Error(
				'pulsopay_wp_metrics_error',
				__( 'No se pudieron consultar las métricas de ahorro en este momento.', 'pulsopay-wp' )
			);
		}

		set_transient( $cache_key, $data, 30 );
		return $data;
	}

	/**
	 * Render widget HTML inside WP Admin Dashboard.
	 */
	public static function render_widget() {
		$settings     = pulsopay_wp_get_settings();
		$aws_api_url  = isset( $settings['aws_api_url'] ) ? untrailingslashit( (string) $settings['aws_api_url'] ) : '';
		$store_id     = ! empty( $settings['store_id'] ) ? (string) $settings['store_id'] : pulsopay_wp_default_store_id();
		$settings_url = admin_url( 'options-general.php?page=pulsopay-wp' );

		if ( '' === $aws_api_url ) {
			printf(
				'<p>%s</p><p><a class="button button-secondary" href="%s">%s</a></p>',
				esc_html__( 'Configura la URL del API Gateway de AWS en Ajustes > PulsoPay para ver tu ahorro en comisiones.', 'pulsopay-wp' ),
				esc_url( $settings_url ),
				esc_html__( 'Configurar PulsoPay', 'pulsopay-wp' )
			);
			return;
		}

		$force_refresh = isset( $_GET['pulsopay_wp_refresh'], $_GET['_wpnonce'] )
			&& wp_verify_nonce( sanitize_text_field( wp_unslash( $_GET['_wpnonce'] ) ), 'pulsopay_wp_refresh_savings' );

		$shared_secret = isset( $settings['shared_secret'] ) ? (string) $settings['shared_secret'] : '';
		$metrics       = self::fetch_metrics( $aws_api_url, $store_id, $shared_secret, $force_refresh );
		if ( is_wp_error( $metrics ) ) {
			printf(
				'<p style="color:#b91c1c;">%s</p>',
				esc_html( $metrics->get_error_message() )
			);
			return;
		}

		$total_mxn   = isset( $metrics['total_collected_mxn'] ) ? (float) $metrics['total_collected_mxn'] : 0.0;
		$savings_mxn = isset( $metrics['estimated_savings_mxn'] ) ? (float) $metrics['estimated_savings_mxn'] : 0.0;
		$paid_count  = isset( $metrics['paid_transactions_count'] ) ? absint( $metrics['paid_transactions_count'] ) : 0;

		$refresh_url = wp_nonce_url(
			add_query_arg( 'pulsopay_wp_refresh', '1', admin_url( 'index.php' ) ),
			'pulsopay_wp_refresh_savings'
		);
		?>
		<div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:12px;">
			<div style="padding:12px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px;">
				<div style="font-size:12px; color:#475569; margin-bottom:4px;">
					<?php esc_html_e( 'Total cobrado con CoDi®', 'pulsopay-wp' ); ?>
				</div>
				<div style="font-size:20px; font-weight:700; color:#0f172a;">
					$<?php echo esc_html( number_format( $total_mxn, 2 ) ); ?> MXN
				</div>
			</div>
			<div style="padding:12px; background:#ecfdf5; border:1px solid #a7f3d0; border-radius:8px;">
				<div style="font-size:12px; color:#065f46; margin-bottom:4px;">
					<?php esc_html_e( 'Ahorro estimado (vs 3.5%)', 'pulsopay-wp' ); ?>
				</div>
				<div style="font-size:20px; font-weight:700; color:#047857;">
					$<?php echo esc_html( number_format( $savings_mxn, 2 ) ); ?> MXN
				</div>
			</div>
		</div>
		<p style="margin:0 0 10px; color:#475569; font-size:12px;">
			<?php
			printf(
				/* translators: 1: paid count, 2: store ID */
				esc_html__( 'Pagos confirmados: %1$d · Store ID: %2$s', 'pulsopay-wp' ),
				$paid_count,
				esc_html( $store_id )
			);
			?>
		</p>
		<p style="margin:0; display:flex; gap:8px; align-items:center;">
			<a class="button button-small" href="<?php echo esc_url( $refresh_url ); ?>">
				<?php esc_html_e( 'Actualizar métricas', 'pulsopay-wp' ); ?>
			</a>
			<a href="<?php echo esc_url( $settings_url ); ?>">
				<?php esc_html_e( 'Ajustes de PulsoPay', 'pulsopay-wp' ); ?>
			</a>
		</p>
		<?php
	}
}

PulsoPay_WP_Dashboard_Widget::init();
