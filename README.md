![PulsoPay — Pagos CoDi® sin comisiones para WordPress y WooCommerce](docs/pulsopay-banner.jpg)

# PulsoPay

> **Pagos instantáneos cuenta a cuenta con CoDi® vía PEY (0% comisión) para cualquier sitio WordPress, impulsados por arquitectura serverless en AWS y operación mediante Agentes de IA (MCP).**

[![Live Demo](https://img.shields.io/badge/Demo_en_Vivo-buildershop.softwaregambit.com-059669?style=flat-square)](https://buildershop.softwaregambit.com)
[![WordPress](https://img.shields.io/badge/WordPress-Shortcode_%2B_WooCommerce-21759B?style=flat-square&logo=wordpress&logoColor=white)](./plugin)
[![AWS CDK](https://img.shields.io/badge/AWS_Serverless-CDK_v2_%7C_Lambda_%7C_DynamoDB-FF9900?style=flat-square&logo=amazonaws&logoColor=white)](./infra)
[![MCP](https://img.shields.io/badge/MCP-FastMCP_Python-111827?style=flat-square)](./mcp-server)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=flat-square)](#despliegue-self-hosted-en-tu-propia-cuenta-aws)

---

## ¿Qué es PulsoPay?

Las pasarelas tradicionales en México cobran alrededor de **3.5% + IVA por cada venta**, retienen fondos y añaden fricción al cobro digital. **PulsoPay** permite que **cualquier sitio WordPress** —desde páginas de servicios, consultorios, eventos o landings hasta tiendas completas— cobre directo a su cuenta bancaria con **CoDi® vía PEY (0% comisión)**.

El proyecto incluye dos plugins listos para instalar:
- **`pulsopay-wp` (Universal para todo WordPress):** cobra en cualquier página o entrada insertando el shortcode `[pulsopay]`, sin depender de plataformas de carrito.
- **`pulsopay-woocommerce` (Especializado para e-commerce):** integración nativa con Checkout Clásico, **WooCommerce Checkout Block**, conciliación automática de órdenes (`processing` / `completed`) y dashboard de ahorro en comisiones.

> **Prueba la demo en vivo:** [https://buildershop.softwaregambit.com](https://buildershop.softwaregambit.com)

---

## Capturas de Pantalla

| Tienda Demo (Productos Software Gambit) | Checkout WooCommerce Blocks (QR + Push) |
| :---: | :---: |
| ![Tienda demo con productos virtuales Software Gambit](docs/tienda-demo-shop.png) | ![Opciones de pago CoDi en WooCommerce Checkout](docs/checkout-opciones-codi.png) |

| Cobro Rápido QR (`[pulsopay]`) | Cobro CoDi® Push en Tiempo Real |
| :---: | :---: |
| ![Cobro rápido QR CoDi con contador en vivo](docs/cobro-qr-codi.png) | ![Pantalla de cobro CoDi Push pendiente con reenvío](docs/cobro-push-codi.png) |

| Wizard de Configuración (Cloud / Self-Hosted) | Widget de Ahorro en WP Admin |
| :---: | :---: |
| ![Wizard de PulsoPay Cloud y Self-Hosted](docs/wizard-setup-cloud.png) | ![Widget de ahorro en comisiones CoDi en WP Admin](docs/widget-ahorro-wp.png) |

**Historial de Cobros en WordPress Universal (`[pulsopay]`):**

![Historial de cobros recientes del shortcode pulsopay](docs/historial-cobros-wp.png)

---

## Tecnologías de Nube y Stack

PulsoPay está construido sobre infraestructura 100% serverless (pago por uso, sin servidores encendidos 24/7):

| Capa | Tecnología | Rol en el sistema |
| :--- | :--- | :--- |
| **Infraestructura como Código** | **AWS CDK v2 (Python)** | Despliegue reproducible de API, funciones, base de datos y permisos IAM. |
| **API Edge** | **Amazon API Gateway (HTTP API)** | Exposición HTTPS de baja latencia con CORS habilitado. |
| **Cómputo** | **AWS Lambda (Python 3.11+)** | Creación de cobros, verificación de webhooks (Standard Webhooks), polling, métricas y simulador demo. |
| **Persistencia** | **Amazon DynamoDB (On-Demand)** | Tabla `PeyCodiTransactions` (`pey_reference` como PK e índice `OrderIdIndex` por `store_id` + `order_id`) con idempotencia estricta. |
| **Frontend / CMS** | **WordPress (PHP 8.x + Vanilla JS)** | Plugin universal (`[pulsopay]`), pasarela WooCommerce (`WC_Payment_Gateway` + Blocks), QR dinámico (`qrcodejs`) y Widget de Ahorro. |
| **Red de Pagos** | **API de PEY (`api.pey.mx`) + CoDi®** | Generación de QR CoDi® y notificaciones Push a 10 dígitos conectadas a Banxico / SPEI. |
| **Capa Agéntica** | **Python MCP (`MCPServer` / `FastMCP`)** | Operación conversacional conectada vía HTTPS firmado con HMAC al API Gateway (sin credenciales IAM). |

---

## Implementación Rápida y Modelo de Licencias (MIT + Cloud)

PulsoPay está publicado bajo **licencia MIT** (código abierto y uso comercial permitido) con dos modalidades compatibles desde el **Asistente de Activación (Wizard)** en **WooCommerce → PulsoPay Setup**:

1. **Self-Hosted (Gratis / MIT):** despliegas tu propia instancia aislada de AWS CDK (ver sección siguiente) y conectas tu URL + `WC_SHARED_SECRET` en el Paso 1 del Wizard.
2. **PulsoPay Cloud (Infraestructura Administrada):** activas tu tienda pagando una suscripción fija vía **CoDi®** dentro del propio Wizard (manteniendo **0% de comisión por venta** y credenciales HMAC aisladas por tienda en `PulsoPayTenants`).

### Instalación en 4 pasos
1. Descarga el plugin desde **[GitHub Releases](https://github.com/Reti500/pulsopay/releases)**:
   - `pulsopay-wp-X.Y.Z.zip` para cualquier WordPress (vía shortcode).
   - `pulsopay-woocommerce-X.Y.Z.zip` si usas WooCommerce.
2. En WordPress ve a **Plugins → Añadir nuevo → Subir plugin**, instala el `.zip` y actívalo.
3. En WooCommerce entra a **WooCommerce → PulsoPay Setup**, completa los 3 pasos (Plan Cloud o Self-Hosted → Activación → `PEY API Key` de [pey.mx](https://pey.mx)).
4. En sitios sin WooCommerce configura **Ajustes → PulsoPay** y agrega en cualquier página:
   ```text
   [pulsopay amount="150" concept="Consulta o Servicio" button_text="Pagar con CoDi®"]
   ```

---

## Despliegue Self-Hosted en tu Propia Cuenta AWS

PulsoPay está publicado bajo **licencia MIT**. Cualquier empresa o desarrollador puede alojar y compilar todo el ecosistema en su propia infraestructura (entrando cómodamente en el **AWS Free Tier** para volúmenes iniciales):

1. **Clonar el repositorio:** `git clone git@github.com:Reti500/pulsopay.git`
2. **Configurar variables de entorno locales (`infra/.env`):** crea el archivo `infra/.env` (ignorado por Git) con las siguientes variables:
   - **`PEY_WEBHOOK_SECRET`**: Secreto de Standard Webhooks que firma los avisos de pago entrantes desde PEY.
     - *Dónde obtenerlo:* Panel de Desarrollador de [pey.mx](https://pey.mx) al registrar la URL `https://<tu-api-gateway>/webhooks/pey`.
     - *Ejemplo:* `PEY_WEBHOOK_SECRET=whsec_tu_secreto_generado_en_pey`
   - **`WC_SHARED_SECRET`**: Clave secreta HMAC compartida entre tu backend AWS y tu tienda WooCommerce para validar el callback de orden pagada.
     - *Dónde obtenerla:* La generas tú mismo (p. ej. `openssl rand -hex 32`) y la pegas exactamente igual en los ajustes de WooCommerce.
     - *Ejemplo:* `WC_SHARED_SECRET=a1b2c3d4e5f6...clave_aleatoria_larga`
   - **`DEMO_SIMULATE_SECRET`**: Clave privada que protege el endpoint de simulación (`/dev/simulate-webhook`) cuando activas el Modo Demo en WordPress.
     - *Dónde obtenerla:* La generas tú mismo (`openssl rand -hex 16`) y la pegas en el campo **Secreto Demo** del plugin (déjala vacía en producción si quieres deshabilitar la simulación).
     - *Ejemplo:* `DEMO_SIMULATE_SECRET=f9e8d7c6b5a4...clave_demo`
   - **`PEY_API_KEY`** *(solo para correr pruebas E2E locales como `infra/tests/e2e_smoke.py`; en producción cada comercio la guarda en su WordPress)*: Tu llave Bearer de PEY.
     - *Dónde obtenerla:* Sección de API Keys en [pey.mx](https://pey.mx).
     - *Ejemplo:* `PEY_API_KEY=sk_live_tu_llave_privada_de_pey`
3. **Desplegar nube con AWS CDK:** crear entorno virtual en `infra/`, instalar `requirements.txt`, cargar `infra/.env` y ejecutar `cdk deploy` para aprovisionar DynamoDB, API Gateway y las 5 Lambdas (obtendrás `ApiBaseUrl` como salida).
4. **Compilar los plugins:** ejecutar `bash plugin/build-zip.sh` para validar sintaxis PHP (`php -l`) y generar los `.zip` instalables de WordPress y WooCommerce listos para subir (o automatizar todo vía GitHub Actions en `.github/workflows/release.yml`).

---

## Servidor MCP (Model Context Protocol) y Casos de Uso

PulsoPay incluye un servidor MCP nativo en Python (`/mcp-server`) que se comunica exclusivamente con tu **AWS API Gateway firmado con HMAC-SHA256** (sin requerir `boto3` ni credenciales IAM locales) para que cualquier agente de IA (**Claude Desktop**, **Cursor**, **Gemini CLI / Antigravity**) opere cobros y finanzas con lenguaje natural.

### Herramientas disponibles
- `create_codi_charge(order_id, amount_mxn, mode="qr", phone=None)` — Genera un cobro QR o Push CoDi®.
- `check_codi_status(pey_reference)` — Consulta el estado en tiempo real (`PENDING`, `PAID`, `EXPIRED`).
- `get_codi_savings_report(store_id="")` — Calcula volumen cobrado y ahorro estimado frente al 3.5% tradicional.
- `reissue_expired_charge(order_id, amount_mxn, mode="qr", phone=None, previous_pey_reference=None)` — Verifica que el cobro anterior no esté pagado ni vigente y regenera un cobro QR o Push.

### Casos de uso prácticos
- **Cierre de ventas por chat / WhatsApp:** *"Genera un cobro CoDi Push por \$450 MXN al 5512345678 para el pedido 842"* → el agente emite el cobro y entrega la referencia al instante.
- **Soporte a clientes sin entrar al panel:** *"El cliente de la orden 842 dice que expiró su QR, reemítelo"* → verifica que no esté pagado y genera un cobro nuevo.
- **Inteligencia financiera instantánea:** *"¿Cuánto llevamos cobrado con CoDi este mes y cuánto nos hemos ahorrado en comisiones?"* → consulta el ahorro neto en MXN en segundos.
- **Verificación operativa:** *"Revisa si la referencia 356d21fbf6 ya se liquidó"* → confirma el estado real en AWS.

### Demo rápida del Servidor MCP
```bash
# Instalar SDK MCP y ejecutar cliente de prueba en vivo por stdio
python3 -m venv mcp-server/.venv
mcp-server/.venv/bin/pip install -r mcp-server/requirements.txt
mcp-server/.venv/bin/python mcp-server/demo_mcp.py

# O abrir el Inspector visual oficial en tu navegador:
npx @modelcontextprotocol/inspector mcp-server/.venv/bin/python mcp-server/server.py
```

> Plantillas listas para conectar en [`mcp-server/claude_desktop_config.example.json`](./mcp-server/claude_desktop_config.example.json) y [`mcp-server/gemini_settings.example.json`](./mcp-server/gemini_settings.example.json).

---

## Arquitectura C4 (Nivel 2: Contenedores)

```mermaid
flowchart TB
    Buyer(["Persona: Comprador\nPaga bienes o servicios con CoDi"])
    Merchant(["Persona: Comerciante / Operador\nAdministra WordPress o consulta via IA"])

    subgraph PulsoPay_System["Limite del Sistema: PulsoPay"]
        WP_Container["Contenedor: WordPress Plugins\n(PHP 8.x + Vanilla JS + qrcodejs)\nShortcode universal y Pasarela WooCommerce,\npolling 3s, webhook HMAC y Widget de Ahorro"]
        API_Container["Contenedor: AWS API Gateway\n(HTTP API + CORS)\nEnrutamiento HTTPS de baja latencia"]
        Lambda_Container["Contenedor: AWS Lambda Functions\n(Python 3.11+)\ncreate_charge, pey_webhook, check_status,\nget_savings y simulate_webhook"]
        DB_Container[("Contenedor: Amazon DynamoDB\n(On-Demand)\nTabla PeyCodiTransactions\nPK: pey_reference | GSI: OrderIdIndex")]
        MCP_Container["Contenedor: Servidor MCP\n(Python MCP SDK + HMAC)\n4 tools para agentes IA"]
    end

    AIClient["Sistema Externo: Cliente IA\n(Claude Desktop / Cursor / Gemini)"]
    PEYSystem["Sistema Externo: API de PEY\n(api.pey.mx - Standard Webhooks)"]
    BankSystem["Sistema Externo: Red CoDi / App Bancaria\n(Banxico SPEI)"]

    Buyer -->|"Checkout / Shortcode (HTTPS)"| WP_Container
    WP_Container -->|"POST /charges, GET /charges, GET /metrics/savings (HTTPS)"| API_Container
    API_Container -->|"Invoca handlers"| Lambda_Container
    Lambda_Container -->|"Lee / Escribe con idempotencia (AWS SDK)"| DB_Container
    Lambda_Container -->|"Callback firmado HMAC-SHA256 (HTTPS)"| WP_Container

    Lambda_Container -->|"POST /codi/qr y /codi/pn (Bearer Auth)"| PEYSystem
    PEYSystem -->|"Webhook firmado Standard Webhooks (HTTPS)"| API_Container
    PEYSystem -->|"QR dinamico / Notificacion Push"| BankSystem
    Buyer -->|"Autoriza pago SPEI/CoDi"| BankSystem

    Merchant -->|"Consulta widget en WP Admin"| WP_Container
    Merchant -->|"Lenguaje natural"| AIClient
    AIClient -->|"MCP stdio / JSON-RPC"| MCP_Container
    MCP_Container -->|"Cobros, estado y metricas (HTTPS + HMAC-SHA256)"| API_Container
```
