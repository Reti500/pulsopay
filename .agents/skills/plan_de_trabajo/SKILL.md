---
name: plan_de_trabajo
description: Plan de trabajo estricto de 10 horas en 5 fases para construir e integrar CoDi® PEY + WooCommerce + AWS CDK + MCP.
---

# Plan de Trabajo Estricto (10 Horas)

> **Regla de oro:** No avanzar a la siguiente fase hasta que la fase actual compile, despliegue o pase su prueba mínima.

## Fase 1: Infraestructura Base en AWS CDK (Horas 1–2)
- [ ] **1.1** Inicializar proyecto AWS CDK en Python dentro de `/infra`.
- [ ] **1.2** Definir tabla DynamoDB `PeyCodiTransactions`:
  - Partition Key: `pey_reference` (String).
  - GSI `OrderIdIndex`: PK `store_id` (String), SK `order_id` (String).
  - Atributos: `amount_cents`, `status` (`PENDING`, `PAID`, `EXPIRED`), `created_at`, `expires_at`, `wc_callback_url`.
- [ ] **1.3** Definir HTTP API Gateway con CORS habilitado y rutas:
  - `POST /charges`
  - `POST /webhooks/pey`
  - `GET /charges/{reference}`
  - `GET /metrics/savings`
  - `POST /dev/simulate-webhook`
- [ ] **1.4** Ejecutar `cdk synth` y `cdk deploy` y guardar la URL base del API Gateway.

## Fase 2: Lambdas de Negocio en Python (Horas 2–4)
- [ ] **2.1** Crear cliente HTTP reutilizable para la API de PEY (leyendo endpoints reales de la documentación de `pey.build`).
- [ ] **2.2** Implementar `create_charge`: recibe `store_id`, `order_id`, `amount_cents`, `type` (`qr` o `push`), `phone` (opcional), `wc_callback_url` y `pey_api_key`. Crea cobro en PEY, guarda en DynamoDB con expiración a 10 min y devuelve QR/Deep Link/referencia.
- [ ] **2.3** Implementar `pey_webhook`: valida firma de PEY, verifica idempotencia en DynamoDB (si ya está `PAID`, responde `200 OK` sin duplicar), actualiza a `PAID` y notifica al `wc_callback_url` de WooCommerce con firma HMAC.
- [ ] **2.4** Implementar `check_status`: consulta DynamoDB por `pey_reference`; si pasó `expires_at` y sigue `PENDING`, actualiza y devuelve `EXPIRED`.
- [ ] **2.5** Implementar `get_savings`: suma `amount_cents` de transacciones `PAID` para un `store_id` y calcula ahorro estimado (`total * 0.035`).
- [ ] **2.6** Implementar `simulate_webhook`: endpoint protegido por header secreto que dispara el mismo flujo que `pey_webhook` para demos en vivo.

## Fase 3: Plugin de WooCommerce + Widget de Ahorro (Horas 4–7)
- [ ] **3.1** Crear estructura en `/plugin/pey-codi-woocommerce/` con archivo principal `pey-codi-woocommerce.php`.
- [ ] **3.2** Extender `WC_Payment_Gateway`:
  - Campos de ajustes: `enabled`, `title`, `description`, `pey_api_key`, `aws_api_url`, `shared_secret`, `enable_qr`, `enable_push`, `demo_mode`.
  - Campos en checkout: selector de QR o Push (input de 10 dígitos si elige Push).
- [ ] **3.3** Implementar `process_payment($order_id)`:
  - Leer `$order->get_total()` en PHP (nunca desde el frontend).
  - Llamar a `POST /charges` en AWS, guardar `pey_reference` y datos del QR en post meta de la orden y redirigir a la página de pago de la orden.
- [ ] **3.4** Crear vista de pago + `assets/js/codi-polling.js`:
  - Mostrar QR, Deep Link, temporizador regresivo de 10 minutos.
  - Hacer polling cada 3 segundos a `GET /charges/{reference}`.
  - Si expira, mostrar botón "Generar nuevo cobro CoDi".
  - Si `demo_mode` está activo, mostrar botón "Simular Pago CoDi (Demo Jueces)".
- [ ] **3.5** Registrar callback `woocommerce_api_pey_codi_webhook`: validar firma HMAC de AWS y ejecutar `$order->payment_complete()`.
- [ ] **3.6** Agregar Dashboard Widget (`wp_add_dashboard_widget`) que consulte `GET /metrics/savings` y muestre Total Cobrado y Ahorro en Comisiones (MXN).
- [ ] **3.7** Empaquetar carpeta en `pey-codi-woocommerce.zip` e instalar en WordPress.

## Fase 4: Servidor MCP en Python (Horas 7–8.5)
- [ ] **4.1** Crear proyecto `/mcp-server` en Python con `FastMCP` y `boto3`.
- [ ] **4.2** Implementar 4 tools:
  - `create_codi_charge(order_id, amount_mxn, mode, phone=None)`
  - `check_codi_status(pey_reference)`
  - `get_codi_savings_report(store_id)`
  - `reissue_expired_charge(order_id)`
- [ ] **4.3** Configurar `claude_desktop_config.json` (o Cursor) apuntando al servidor MCP local y probar las 4 herramientas con lenguaje natural.

## Fase 5: Pruebas End-to-End y Empaquetado Demo (Horas 8.5–10)
- [ ] **5.1** Probar flujo completo en la tienda en vivo: Carrito -> Checkout CoDi -> Simulación/Pago real -> Orden `processing` -> Actualización del Widget de Ahorro.
- [ ] **5.2** Probar flujo MCP: pedir reporte de ahorro y generar un cobro desde el chat.
- [ ] **5.3** Grabar video demo de 2 minutos y subir `.zip` a GitHub Releases.

## Fase 6: Plugin Universal WordPress + Dual Release
- [ ] **6.1** Crear `/plugin/pulsopay-wp/` con `pulsopay-wp.php` y página de ajustes en **Ajustes → PulsoPay** (`store_id`, `pey_api_key`, `aws_api_url`, `enable_qr`, `enable_push`, `demo_mode`, `demo_secret`).
- [ ] **6.2** Implementar shortcode `[pulsopay amount="150" concept="Servicio"]` que cree el cobro del lado servidor vía `admin-ajax.php`, muestre el QR escaneable (`qrcodejs`), temporizador de 10 min y polling cada 3 s.
- [ ] **6.3** Reutilizar el Dashboard Widget de Ahorro (`GET /metrics/savings`) para sitios WordPress sin WooCommerce.
- [ ] **6.4** Empaquetar y publicar ambos zips (`pulsopay-woocommerce-X.Y.Z.zip` y `pulsopay-wp-X.Y.Z.zip`) en GitHub Releases.
