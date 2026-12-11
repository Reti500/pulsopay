<?php
/**
 * Plugin Name:       PulsoPay - Pagos CoDi® vía PEY para WordPress
 * Plugin URI:        https://github.com/Reti500/pulsopay
 * Description:       Cobra con CoDi® vía PEY en cualquier sitio WordPress mediante shortcode [pulsopay], sin depender de WooCommerce.
 * Version:           1.1.2
 * Author:            PulsoPay
 * License:           MIT
 * License URI:       https://opensource.org/licenses/MIT
 * Requires at least: 6.0
 * Requires PHP:      8.0
 * Text Domain:       pulsopay-wp
 */

defined( 'ABSPATH' ) || exit;

define( 'PULSOPAY_WP_VERSION', '1.1.2' );
define( 'PULSOPAY_WP_PLUGIN_FILE', __FILE__ );
define( 'PULSOPAY_WP_PLUGIN_DIR', plugin_dir_path( __FILE__ ) );
define( 'PULSOPAY_WP_PLUGIN_URL', plugin_dir_url( __FILE__ ) );
define( 'PULSOPAY_WP_OPTION_KEY', 'pulsopay_wp_settings' );

/**
 * Derive default store_id from site host.
 *
 * @return string
 */
function pulsopay_wp_default_store_id(): string {
	$host = wp_parse_url( home_url(), PHP_URL_HOST );
	return $host ? sanitize_key( $host ) : 'default-wp-site';
}

/**
 * Return plugin settings merged with defaults.
 *
 * @return array
 */
function pulsopay_wp_get_settings(): array {
	$saved    = get_option( PULSOPAY_WP_OPTION_KEY, array() );
	$defaults = array(
		'store_id'      => pulsopay_wp_default_store_id(),
		'pey_api_key'   => '',
		'aws_api_url'   => '',
		'shared_secret' => '',
		'enable_qr'     => 'yes',
		'enable_push'   => 'yes',
		'demo_mode'     => 'no',
		'demo_secret'   => '',
	);
	return wp_parse_args( is_array( $saved ) ? $saved : array(), $defaults );
}

/**
 * Sanitize PulsoPay settings before saving to wp_options.
 *
 * @param mixed $raw Raw POST settings array.
 * @return array
 */
function pulsopay_wp_sanitize_settings( $raw ): array {
	$input = is_array( $raw ) ? $raw : array();

	$store_id = isset( $input['store_id'] ) ? sanitize_text_field( (string) $input['store_id'] ) : '';
	if ( '' === $store_id ) {
		$store_id = pulsopay_wp_default_store_id();
	}

	return array(
		'store_id'      => $store_id,
		'pey_api_key'   => isset( $input['pey_api_key'] ) ? sanitize_text_field( (string) $input['pey_api_key'] ) : '',
		'aws_api_url'   => isset( $input['aws_api_url'] ) ? untrailingslashit( esc_url_raw( (string) $input['aws_api_url'] ) ) : '',
		'shared_secret' => isset( $input['shared_secret'] ) ? sanitize_text_field( (string) $input['shared_secret'] ) : '',
		'enable_qr'     => ! empty( $input['enable_qr'] ) ? 'yes' : 'no',
		'enable_push'   => ! empty( $input['enable_push'] ) ? 'yes' : 'no',
		'demo_mode'     => ! empty( $input['demo_mode'] ) ? 'yes' : 'no',
		'demo_secret'   => isset( $input['demo_secret'] ) ? sanitize_text_field( (string) $input['demo_secret'] ) : '',
	);
}

/**
 * Register Settings API fields for Ajustes -> PulsoPay.
 */
function pulsopay_wp_register_settings() {
	register_setting(
		'pulsopay_wp_settings_group',
		PULSOPAY_WP_OPTION_KEY,
		array(
			'type'              => 'array',
			'sanitize_callback' => 'pulsopay_wp_sanitize_settings',
			'default'           => pulsopay_wp_get_settings(),
		)
	);

	add_settings_section(
		'pulsopay_wp_main_section',
		__( 'Conexión con AWS y PEY', 'pulsopay-wp' ),
		function () {
			echo '<p>' . esc_html__( 'Configura tus credenciales para aceptar pagos con CoDi® en cualquier página o entrada usando el shortcode [pulsopay].', 'pulsopay-wp' ) . '</p>';
		},
		'pulsopay-wp'
	);

	$fields = array(
		array( 'store_id', __( 'Store ID', 'pulsopay-wp' ), 'text', __( 'Identificador único del sitio para reportes de ahorro en AWS.', 'pulsopay-wp' ) ),
		array( 'pey_api_key', __( 'PEY API Key', 'pulsopay-wp' ), 'password', __( 'Llave Bearer de tu cuenta en PEY (pey.mx).', 'pulsopay-wp' ) ),
		array( 'aws_api_url', __( 'URL del API Gateway (AWS)', 'pulsopay-wp' ), 'url', __( 'URL base de tu API Gateway (sin /charges al final).', 'pulsopay-wp' ) ),
		array( 'shared_secret', __( 'Secreto Compartido HMAC (WC_SHARED_SECRET)', 'pulsopay-wp' ), 'password', __( 'Debe coincidir con WC_SHARED_SECRET en AWS Lambda para autenticar peticiones.', 'pulsopay-wp' ) ),
		array( 'enable_qr', __( 'Habilitar CoDi® QR', 'pulsopay-wp' ), 'checkbox', __( 'Permitir pagos escaneando código QR', 'pulsopay-wp' ) ),
		array( 'enable_push', __( 'Habilitar CoDi® Push', 'pulsopay-wp' ), 'checkbox', __( 'Permitir pagos por notificación Push a 10 dígitos', 'pulsopay-wp' ) ),
		array( 'demo_mode', __( 'Modo Demo', 'pulsopay-wp' ), 'checkbox', __( 'Mostrar botón Simular Pago CoDi en el shortcode', 'pulsopay-wp' ) ),
		array( 'demo_secret', __( 'Secreto Demo', 'pulsopay-wp' ), 'password', __( 'Debe coincidir con DEMO_SIMULATE_SECRET en AWS.', 'pulsopay-wp' ) ),
	);

	foreach ( $fields as $field ) {
		list( $key, $label, $type, $help ) = $field;
		add_settings_field(
			'pulsopay_wp_' . $key,
			$label,
			function () use ( $key, $type, $help ) {
				$settings = pulsopay_wp_get_settings();
				$value    = isset( $settings[ $key ] ) ? (string) $settings[ $key ] : '';
				$name     = PULSOPAY_WP_OPTION_KEY . '[' . $key . ']';

				if ( 'checkbox' === $type ) {
					printf(
						'<label><input type="checkbox" name="%1$s" value="yes" %2$s /> %3$s</label>',
						esc_attr( $name ),
						checked( $value, 'yes', false ),
						esc_html( $help )
					);
				} else {
					printf(
						'<input type="%1$s" name="%2$s" value="%3$s" class="regular-text" /><p class="description">%4$s</p>',
						esc_attr( $type ),
						esc_attr( $name ),
						esc_attr( $value ),
						esc_html( $help )
					);
				}
			},
			'pulsopay-wp',
			'pulsopay_wp_main_section'
		);
	}
}
add_action( 'admin_init', 'pulsopay_wp_register_settings' );

/**
 * Add Ajustes -> PulsoPay menu item.
 */
function pulsopay_wp_add_admin_menu() {
	add_options_page(
		__( 'PulsoPay CoDi®', 'pulsopay-wp' ),
		__( 'PulsoPay', 'pulsopay-wp' ),
		'manage_options',
		'pulsopay-wp',
		'pulsopay_wp_render_settings_page'
	);
}
add_action( 'admin_menu', 'pulsopay_wp_add_admin_menu' );

/**
 * Render the Ajustes -> PulsoPay settings page.
 */
function pulsopay_wp_render_settings_page() {
	if ( ! current_user_can( 'manage_options' ) ) {
		return;
	}
	?>
	<div class="wrap">
		<h1><?php esc_html_e( 'PulsoPay — Pagos CoDi® para WordPress', 'pulsopay-wp' ); ?></h1>
		<form method="post" action="options.php">
			<?php
			settings_fields( 'pulsopay_wp_settings_group' );
			do_settings_sections( 'pulsopay-wp' );
			submit_button();
			?>
		</form>
		<hr />
		<h2><?php esc_html_e( 'Cómo usar el Shortcode', 'pulsopay-wp' ); ?></h2>
		<p><?php esc_html_e( 'Pega el siguiente shortcode en cualquier página, entrada o landing:', 'pulsopay-wp' ); ?></p>
		<code>[pulsopay amount="150" concept="Consulta médica" button_text="Pagar con CoDi®"]</code>

		<hr />
		<h2><?php esc_html_e( 'Historial de Cobros Recientes ([pulsopay])', 'pulsopay-wp' ); ?></h2>
		<?php
		$payments = get_option( 'pulsopay_wp_payments', array() );
		if ( ! is_array( $payments ) || empty( $payments ) ) :
			?>
			<p><?php esc_html_e( 'Aún no hay cobros registrados desde el shortcode [pulsopay].', 'pulsopay-wp' ); ?></p>
		<?php else : ?>
			<?php $recent_payments = array_reverse( $payments, true ); ?>
			<table class="widefat striped" style="max-width: 980px; margin-top: 12px;">
				<thead>
					<tr>
						<th><?php esc_html_e( 'Referencia PEY', 'pulsopay-wp' ); ?></th>
						<th><?php esc_html_e( 'Concepto', 'pulsopay-wp' ); ?></th>
						<th><?php esc_html_e( 'Monto (MXN)', 'pulsopay-wp' ); ?></th>
						<th><?php esc_html_e( 'Tipo', 'pulsopay-wp' ); ?></th>
						<th><?php esc_html_e( 'Estado', 'pulsopay-wp' ); ?></th>
						<th><?php esc_html_e( 'Fecha', 'pulsopay-wp' ); ?></th>
					</tr>
				</thead>
				<tbody>
					<?php foreach ( array_slice( $recent_payments, 0, 25, true ) as $payment ) : ?>
						<?php
						$amount_mxn = isset( $payment['amount_cents'] ) ? ( (int) $payment['amount_cents'] / 100 ) : 0;
						$status_raw = isset( $payment['status'] ) ? (string) $payment['status'] : 'PENDING';
						$status_lbl = ( 'PAID' === $status_raw )
							? __( 'PAGADO', 'pulsopay-wp' )
							: __( 'PENDIENTE', 'pulsopay-wp' );
						$ts         = ! empty( $payment['paid_at'] ) ? (int) $payment['paid_at'] : (int) ( $payment['created_at'] ?? 0 );
						?>
						<tr>
							<td><code><?php echo esc_html( (string) ( $payment['pey_reference'] ?? '' ) ); ?></code></td>
							<td><?php echo esc_html( (string) ( $payment['concept'] ?? '' ) ); ?></td>
							<td><?php echo esc_html( '$' . number_format( $amount_mxn, 2 ) ); ?></td>
							<td><?php echo esc_html( strtoupper( (string) ( $payment['mode'] ?? 'qr' ) ) ); ?></td>
							<td><strong><?php echo esc_html( $status_lbl ); ?></strong></td>
							<td><?php echo esc_html( $ts > 0 ? wp_date( 'Y-m-d H:i:s', $ts ) : '-' ); ?></td>
						</tr>
					<?php endforeach; ?>
				</tbody>
			</table>
		<?php endif; ?>
	</div>
	<?php
}

/**
 * Load optional shortcode and dashboard widget modules when present.
 */
function pulsopay_wp_init_plugin() {
	$shortcode_file = PULSOPAY_WP_PLUGIN_DIR . 'includes/class-pulsopay-wp-shortcode.php';
	if ( file_exists( $shortcode_file ) ) {
		require_once $shortcode_file;
	}

	$widget_file = PULSOPAY_WP_PLUGIN_DIR . 'includes/class-pulsopay-wp-dashboard-widget.php';
	if ( file_exists( $widget_file ) ) {
		require_once $widget_file;
	}
}
add_action( 'plugins_loaded', 'pulsopay_wp_init_plugin' );
