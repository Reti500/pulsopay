---
name: proyecto
description: Especificación del proyecto CoDi® PEY + WooCommerce + MCP (Hackatón México), incluyendo propósito, arquitectura AWS/WordPress/MCP, alcance del MVP y exclusiones.
---

# CoDi® PEY + WooCommerce + MCP (Hackatón México)

## 1. Propósito
Construir un plugin nativo de pagos para WordPress (WooCommerce) que permita cobrar con **CoDi® vía PEY (0% comisión)** respaldado por una arquitectura serverless en AWS, añadiendo dos diferenciadores clave:
1. **Dashboard de Ahorro en Comisiones** dentro de WordPress (calculado en tiempo real desde AWS).
2. **Servidor MCP (Model Context Protocol)** en Python para operar cobros, consultar estados y obtener reportes de ahorro desde cualquier agente de IA.

## 2. Arquitectura y Stack Obligatorio
- **Infraestructura como Código:** AWS CDK (Python).
- **Backend:** AWS API Gateway (HTTP API) + AWS Lambda (Python 3.11+) + Amazon DynamoDB (On-Demand).
- **Tienda:** WordPress + WooCommerce (Plugin nativo en PHP + JS extendiendo `WC_Payment_Gateway`).
- **Capa Agéntica:** Servidor MCP en Python (`mcp` / `FastMCP`) conectado directamente a DynamoDB y a la API de PEY / WooCommerce.

## 3. Alcance (Qué SÍ incluye el MVP de 1 día)
- **Backend AWS:**
  - Tabla DynamoDB `PeyCodiTransactions` con idempotencia por `pey_reference`.
  - Endpoints: `POST /charges` (crear QR o Push 10 dígitos), `POST /webhooks/pey` (conciliación con validación de firma), `GET /charges/{reference}` (polling de estado), `GET /metrics/savings` (cálculo de ahorro vs 3.5% de comisión tradicional) y `POST /dev/simulate-webhook` (solo habilitado en modo pruebas para demo de jueces).
- **Plugin WooCommerce (`.zip` instalable):**
  - Pantalla de ajustes (`PEY_API_KEY`, URL del API Gateway, secreto compartido, toggles de QR y Push).
  - Checkout nativo con render de QR CoDi, Deep Link, opción de Push a 10 dígitos, temporizador de 10 minutos y botón de regenerar si expira.
  - Polling automático y endpoint webhook en WooCommerce para marcar la orden como `processing` / `completed`.
  - Widget en el Dashboard de WordPress mostrando total cobrado con CoDi y dinero ahorrado en comisiones.
- **Servidor MCP (Python):**
  - 4 herramientas: `create_codi_charge`, `check_codi_status`, `get_codi_savings_report` y `reissue_expired_charge`.

## 4. Fuera de Alcance (Qué NO se hace)
- Integración con Shopify.
- Publicación en el directorio oficial de WordPress.org.
- Reembolsos automáticos, suscripciones recurrentes o multi-moneda (solo MXN).
- Conexión a APIs de LLMs de pago dentro del backend.
