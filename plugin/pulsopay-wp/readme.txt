=== PulsoPay - Pagos CoDi vía PEY para WordPress ===
Contributors: pulsopay
Tags: codi, spei, pey, wordpress, pagos, shortcode
Requires at least: 6.0
Tested up to: 6.7
Requires PHP: 8.0
Stable tag: 1.0.8
License: MIT
License URI: https://opensource.org/licenses/MIT

Cobra con CoDi® vía PEY (0% comisión) en cualquier sitio WordPress mediante el shortcode [pulsopay], sin depender de WooCommerce.

== Description ==

Inserta `[pulsopay amount="150" concept="Servicio" button_text="Pagar con CoDi®"]` en cualquier página o entrada de WordPress para aceptar pagos CoDi® QR y Push con temporizador de 10 minutos, polling en tiempo real y Widget de Ahorro en WP Admin.

== Changelog ==

= 1.0.8 =
* Agrega soporte para firma HMAC en peticiones al backend AWS.
* Traduce etiquetas de estado a español (PENDIENTE, PAGADO, EXPIRADO).
* Corrige box-sizing en inputs y botones, y agrega readme.txt estándar.
