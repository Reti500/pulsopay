# PulsoPay

> **Pagos instantáneos cuenta a cuenta con CoDi® vía PEY para WooCommerce, impulsados por arquitectura serverless en AWS y operación nativa mediante Agentes de IA (MCP).**

[![AWS CDK](https://img.shields.io/badge/AWS_CDK-v2_Python-FF9900?style=flat-square&logo=amazonaws&logoColor=white)](./infra)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](./infra/lambdas)
[![WooCommerce](https://img.shields.io/badge/WooCommerce-WC__Payment__Gateway-96588A?style=flat-square&logo=woocommerce&logoColor=white)](./plugin)
[![MCP](https://img.shields.io/badge/Protocol-FastMCP-111827?style=flat-square)](./mcp-server)
[![CoDi PEY](https://img.shields.io/badge/Pagos-CoDi%C2%AE_v%C3%ADa_PEY-00A86B?style=flat-square)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](#modelo-de-despliegue-costos-y-licencia)

---

## El Problema y la Oportunidad

Las tiendas en línea en México pierden en promedio **3.5% + IVA por cada transacción** en comisiones de pasarelas tradicionales, además de sufrir retenciones de liquidez y contracargos. Mientras tanto, millones de usuarios ya pagan todos los días desde su app bancaria usando **CoDi® / SPEI**.

**PulsoPay** conecta WooCommerce directamente con la infraestructura de **CoDi® vía PEY (0% comisión)**, con una arquitectura serverless desacoplada en AWS que garantiza conciliación idempotente, seguridad en cada cobro y dos diferenciadores pensados para el comercio moderno:

1. **Dashboard de Ahorro en Tiempo Real en WordPress:** Mide exactamente cuánto dinero ha conservado el comercio frente al estándar de 3.5% de las pasarelas tradicionales.
2. **Operación Agéntica con Model Context Protocol (MCP):** Permite consultar cobros, emitir órdenes de pago, regenerar QR expirados y pedir reportes financieros directamente desde Claude, Cursor o cualquier agente compatible.

---

## Arquitectura General (Contenedores)

PulsoPay separa la experiencia de tienda (WordPress/PHP), el núcleo transaccional de alta disponibilidad (AWS Serverless), la red bancaria (PEY / CoDi®) y la capa de automatización con IA (Servidor MCP).

```mermaid
flowchart TB
    User(["Comprador / Cliente en Tienda"])
    Merchant(["Comerciante / Operador IA"])

    subgraph WP_Container["Contenedor 1: Tienda WordPress + WooCommerce (PHP 8.x + JS)"]
        WC_Gateway["Plugin PulsoPay (WC_Payment_Gateway)"]
        WC_Checkout["Checkout CoDi (QR / Deep Link / Push 10 digitos + Timer 10m)"]
        WC_Polling["Polling JS (cada 3s a GET /charges)"]
        WC_Webhook["Endpoint Webhook WooCommerce (Validacion HMAC)"]
        WC_Widget["Dashboard Widget (Ahorro vs 3.5% en MXN)"]
    end

    subgraph AWS_Container["Contenedor 2: Backend Serverless AWS (AWS CDK v2 Python)"]
        APIGW["Amazon API Gateway HTTP API (CORS habilitado)"]
        L_Create["Lambda create_charge (POST /charges)"]
        L_Webhook["Lambda pey_webhook (POST /webhooks/pey)"]
        L_Status["Lambda check_status (GET /charges/{reference})"]
        L_Savings["Lambda get_savings (GET /metrics/savings)"]
        L_Sim["Lambda simulate_webhook (POST /dev/simulate-webhook)"]
        DDB[("Amazon DynamoDB: PeyCodiTransactions | PK: pey_reference | GSI: OrderIdIndex")]
    end

    subgraph PEY_Container["Contenedor 3: Infraestructura de Pagos (PEY + Banxico CoDi)"]
        PEY_API["API de PEY (pey.build)"]
        Bank_App["App Bancaria del Comprador (CoDi / SPEI)"]
    end

    subgraph MCP_Container["Contenedor 4: Capa Agentica (Python FastMCP + boto3)"]
        AI_Client["Cliente IA (Claude Desktop / Cursor)"]
        MCP_Srv["Servidor MCP PulsoPay (4 Tools)"]
    end

    User -->|"1. Elige CoDi en Checkout"| WC_Checkout
    WC_Checkout -->|"2. Submit orden"| WC_Gateway
    WC_Gateway -->|"3. Crea cobro (monto leido en PHP)"| APIGW
    WC_Polling -->|"Consulta estado cada 3s"| APIGW

    APIGW --> L_Create
    APIGW --> L_Webhook
    APIGW --> L_Status
    APIGW --> L_Savings
    APIGW --> L_Sim

    L_Create -->|"Solicita QR / Push"| PEY_API
    L_Create -->|"Guarda PENDING (expira 10m)"| DDB
    L_Status -->|"Lee/Expira estado"| DDB
    L_Savings -->|"Agrega montos PAID"| DDB

    PEY_API -->|"Envia Push / QR CoDi"| Bank_App
    User -->|"Autoriza pago en su banco"| Bank_App
    Bank_App -->|"Liquida SPEI / CoDi"| PEY_API
    PEY_API -->|"Webhook firmado"| APIGW
    L_Webhook -->|"Valida firma + Idempotencia"| DDB
    L_Webhook -->|"Notifica con HMAC"| WC_Webhook
    WC_Webhook -->|"Marca orden processing/completed"| WC_Gateway

    Merchant -->|"Consulta metricas en WP"| WC_Widget
    WC_Widget -->|"GET /metrics/savings"| APIGW

    Merchant -->|"Lenguaje natural"| AI_Client
    AI_Client -->|"Protocolo MCP"| MCP_Srv
    MCP_Srv -->|"Consulta directa (boto3)"| DDB
    MCP_Srv -->|"Emite / Reemite cobros"| PEY_API
```

---

## Flujo Completo del Usuario y Conciliación

Desde que el cliente selecciona CoDi® en el checkout hasta que el pedido queda conciliado y reflejado en el ahorro del comercio:

```mermaid
flowchart TD
    A(["Inicio: Cliente en Checkout de WooCommerce"]) --> B["Selecciona Metodo de Pago CoDi via PEY"]
    B --> C{"Modalidad elegida"}
    C -->|"QR Dinamico / Deep Link"| D["Click en Realizar Pedido"]
    C -->|"Push Celular"| E["Ingresa numero celular a 10 digitos"]
    E --> D

    D --> F["Backend PHP lee $order->get_total() (nunca desde JS)"]
    F --> G["Llama a POST /charges en AWS API Gateway"]
    G --> H["Lambda create_charge solicita cobro a API PEY"]
    H --> I["Guarda registro en DynamoDB: status=PENDING, expires_at=+10min"]
    I --> J["Checkout muestra QR, Deep Link y temporizador de 10:00"]

    J --> K["JS inicia polling cada 3s a GET /charges/{reference}"]
    K --> L{"Estado en DynamoDB"}

    L -->|"PENDING y dentro de tiempo"| M["Cliente abre su app bancaria y aprueba CoDi"]
    M --> N["PEY envia Webhook firmado a POST /webhooks/pey"]
    N --> O{"Firma valida e idempotente?"}
    O -->|"Ya estaba PAID"| P["Responde 200 OK sin duplicar"]
    O -->|"Nueva confirmacion valida"| Q["Actualiza DynamoDB a status=PAID"]
    Q --> R["Lambda envia callback HMAC a WooCommerce"]
    R --> S["WooCommerce ejecuta $order->payment_complete()"]
    S --> T["Orden pasa a processing/completed y Widget actualiza ahorro"]
    T --> U(["Fin: Venta liquidada con 0% comision"])

    L -->|"Paso expires_at (10 min)"| V["check_status marca transaccion como EXPIRED"]
    V --> W["UI muestra boton: Generar nuevo cobro CoDi"]
    W -->|"Usuario regenera"| G
```

---

## Stack Tecnológico y Componentes

| Capa | Tecnología | Responsabilidad |
| :--- | :--- | :--- |
| **IaC** | **AWS CDK v2 (Python)** | Aprovisionamiento reproducible de DynamoDB, API Gateway, Lambdas e IAM. |
| **Compute** | **AWS Lambda (Python 3.11+)** | Creación de cobros, conciliación idempotente de webhooks, polling, métricas y simulador demo. |
| **API** | **Amazon API Gateway (HTTP API)** | Enrutamiento de baja latencia con CORS habilitado. |
| **Base de Datos** | **Amazon DynamoDB (On-Demand)** | Tabla `PeyCodiTransactions` (PK `pey_reference`, GSI `OrderIdIndex` con `store_id` + `order_id`). |
| **E-Commerce** | **WordPress + WooCommerce (PHP 8.x / JS)** | Gateway nativo (`WC_Payment_Gateway`), vista de pago con timer/polling y Widget de ahorro. |
| **Capa Agéntica** | **Python MCP (`FastMCP` + `boto3`)** | 4 herramientas nativas para operar cobros y reportes desde agentes de IA. |

### Contratos de API (HTTP API Gateway)

| Método | Ruta | Función |
| :--- | :--- | :--- |
| `POST` | `/charges` | Crea un cobro CoDi (QR o Push 10 dígitos) y lo registra en DynamoDB con TTL lógico de 10 minutos. |
| `POST` | `/webhooks/pey` | Recibe notificaciones de PEY, valida firma, garantiza idempotencia y notifica a WooCommerce vía HMAC. |
| `GET` | `/charges/{reference}` | Consulta el estado del cobro y transiciona automáticamente a `EXPIRED` si venció `expires_at`. |
| `GET` | `/metrics/savings` | Calcula total cobrado (`PAID`) y ahorro estimado (`total * 0.035`) por `store_id`. |
| `POST` | `/dev/simulate-webhook` | Simulador protegido para pruebas y demos en vivo. |

### Herramientas del Servidor MCP

- `create_codi_charge(order_id, amount_mxn, mode, phone=None)` — Genera un nuevo cobro CoDi QR o Push.
- `check_codi_status(pey_reference)` — Consulta el estado en tiempo real de una referencia.
- `get_codi_savings_report(store_id)` — Devuelve métricas de volumen procesado y ahorro frente al 3.5%.
- `reissue_expired_charge(order_id)` — Reemite automáticamente un cobro cuya ventana de 10 minutos expiró.

---

## Seguridad por Diseño

- **Integridad del monto:** El total de la orden siempre se lee del lado del servidor en PHP (`$order->get_total()`), nunca desde parámetros manipulables en el navegador.
- **Idempotencia estricta:** Cada transacción se indexa por `pey_reference`; webhooks repetidos devuelven `200 OK` sin duplicar pagos ni órdenes.
- **Validación criptográfica:** Verificación de firma en webhooks entrantes de PEY y firma HMAC compartida entre AWS y WooCommerce.
- **Cero secretos en código:** API keys y secretos viven únicamente en configuración del comercio y variables de entorno seguras.

---

## Modelo de Despliegue, Costos y Licencia

PulsoPay está publicado bajo **licencia MIT**, diseñado bajo un esquema 100% serverless (pago por uso, sin servidores encendidos 24/7):

- **Self-Hosted (Gratis / Open Source):** Cualquier comercio o desarrollador puede clonar el repositorio y desplegar su propio backend en su cuenta de AWS ejecutando `cdk deploy`. Gracias a AWS Lambda, HTTP API Gateway y DynamoDB On-Demand, los volúmenes iniciales entran en el **AWS Free Tier** (\$0 USD sin tráfico y centavos de dólar con miles de cobros al mes).
- **PulsoPay Cloud (Modelo SaaS opcional):** Para comercios que prefieren no gestionar infraestructura propia en AWS, el mismo código permite ofrecer un servicio administrado mediante **suscripción mensual fija**, conservando intacta la propuesta de **0% de comisión por transacción** de CoDi®.
- **Limpieza en 1 comando:** Para entornos de demo o pruebas, todos los recursos de AWS pueden eliminarse por completo con `cdk destroy`.

---

## Estructura del Monorepo

```text
pulsopay/
├── infra/                       # Infraestructura AWS CDK v2 (Python) + Lambdas
│   ├── app.py                   # Entrypoint de CDK
│   ├── infra/                   # Definición del stack (DynamoDB, HTTP API, Lambdas)
│   └── lambdas/                 # Handlers Python 3.11+
├── plugin/                      # Plugin nativo instalable para WooCommerce
├── mcp-server/                  # Servidor MCP en Python (FastMCP + boto3)
├── landing/                     # Landing page del proyecto
└── README.md
```

---

## Inicio Rápido (Infraestructura AWS)

```bash
cd infra
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Validar template CloudFormation y desplegar
cdk synth
cdk deploy
```

> Al finalizar el despliegue, CDK imprime `ApiBaseUrl` y `TransactionsTableName` en los outputs del stack para conectar el plugin de WooCommerce y el servidor MCP.
