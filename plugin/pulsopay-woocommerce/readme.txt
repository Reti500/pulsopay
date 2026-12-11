=== PulsoPay - CoDi vía PEY para WooCommerce ===
Contributors: pulsopay
Tags: codi, spei, pey, woocommerce, mexico, pagos
Requires at least: 6.0
Tested up to: 6.7
Requires PHP: 8.0
Stable tag: 1.1.2
License: MIT
License URI: https://opensource.org/licenses/MIT

Acepta pagos instantáneos cuenta a cuenta con CoDi® vía PEY (0% comisión) en WooCommerce, con Checkout Block, HPOS y Dashboard de Ahorro.

== Description ==

PulsoPay conecta tu tienda WooCommerce con CoDi® mediante la API de PEY y una arquitectura serverless en AWS:

* Pagos con código QR dinámico / Deep Link bancario y notificación Push a celular (10 dígitos).
* Soporte para Checkout Clásico, WooCommerce Checkout Block y High-Performance Order Storage (HPOS).
* Conciliación automática con firmas HMAC-SHA256 e idempotencia en DynamoDB.
* Widget en el Escritorio de WordPress con total cobrado y ahorro estimado frente al 3.5% tradicional.

== Changelog ==

= 1.0.8 =
* Corrige box-sizing en campo de teléfono Push en Checkout Block.
* Traduce etiquetas de estado a español (PENDIENTE, PAGADO, EXPIRADO).
* Agrega readme.txt estándar de WordPress.
