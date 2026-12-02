# Centavo — App de Finanzas Personales

**Centavo** es una aplicación de finanzas personales para uso individual diseñada bajo una arquitectura de **microservicios independientes** dentro de un monorepo. Permite registrar y categorizar gastos e ingresos, establecer presupuestos mensuales, recibir alertas automáticas de sobregasto y generar reportes financieros consolidados.

---

## Arquitectura

```mermaid
flowchart LR
    User(("Usuario")) --> FE["frontend\nDashboard SPA\n:8000"]

    FE -->|Login / Registro / JWT| AUTH["auth-service\nAutenticación\n:8001"]
    FE -->|Gastos, ingresos y auto-categorización| TX["transactions-service\nTransacciones\n:8002"]
    FE -->|Límites mensuales y progreso| BDG["budgets-service\nPresupuestos\n:8003"]
    FE -->|Alertas y preferencias| NOTIF["notifications-service\nAlertas\n:8004"]
    FE -->|Reportes mensuales y CSV| REP["reports-service\nReportes Automáticos\n:8005"]

    TX -.->|Valida JWT| AUTH
    BDG -.->|Valida JWT| AUTH
    NOTIF -.->|Valida JWT| AUTH
    REP -.->|Valida JWT| AUTH

    TX -->|Dispara evaluación de límite| BDG
    BDG -->|Consulta gasto acumulado| TX
    BDG -->|Emite alerta de umbral / sobregasto| NOTIF

    REP -->|Agrega gastos e ingresos| TX
    REP -->|Agrega estado de presupuestos| BDG
    REP -->|Agrega conteo de alertas| NOTIF
```

---

## Propósito de cada pieza del monorepo

| Carpeta | Puerto | Base de datos | Propósito |
| :--- | :---: | :--- | :--- |
| **`frontend/`** | `8000` | — | **Dashboard web (SPA)** de Centavo. Ofrece inicio de sesión/registro, resumen mensual con KPIs y gráfico de gastos por categoría, registro de movimientos con previsualización de categorización automática, gestión visual de presupuestos, bandeja de alertas, reportes automáticos descargables en CSV y monitor de salud de los microservicios. |
| **`auth-service/`** | `8001` | `data/auth.db` | **Autenticación e identidad.** Gestiona registro de usuarios, inicio de sesión con contraseñas cifradas (PBKDF2-HMAC-SHA256 + salt), perfil/moneda del usuario y emisión/verificación de tokens JWT (HS256) consumidos por el resto de microservicios. |
| **`transactions-service/`** | `8002` | `data/transactions.db` | **Registro y categorización de gastos e ingresos.** Expone CRUD de transacciones con filtros, resúmenes diarios y por categoría, y un motor de categorización automática por palabras clave. Cada vez que se registra o edita un gasto, notifica a `budgets-service` para evaluar sobregastos. |
| **`budgets-service/`** | `8003` | `data/budgets.db` | **Presupuestos mensuales.** Permite fijar límites por categoría o un límite global (`TOTAL`) con umbral de alerta configurable (por defecto 80%). Consulta el gasto real a `transactions-service` y dispara alertas hacia `notifications-service` cuando se alcanza el umbral o se supera el 100%. |
| **`notifications-service/`** | `8004` | `data/notifications.db` | **Alertas de sobregasto.** Recibe y almacena alertas preventivas (`warning`) y críticas (`exceeded`), deduplica alertas activas actualizando montos en tiempo real, maneja escalamiento de severidad, preferencias del usuario y estado leído/no leído. |
| **`reports-service/`** | `8005` | `data/reports.db` | **Reportes financieros automáticos.** Consolida datos de transacciones, presupuestos y alertas para calcular tasa de ahorro, gasto diario promedio, variación mes a mes, puntaje de salud financiera (0–100) e insights automáticos en español. Guarda snapshots históricos y exporta reportes en CSV. |

---

## Estructura del monorepo

```text
.
├── README.md
├── run_all.py                  # Lanzador único para iniciar todos los servicios en local
├── auth-service/
│   ├── app.py
│   └── requirements.txt
├── transactions-service/
│   ├── app.py
│   └── requirements.txt
├── budgets-service/
│   ├── app.py
│   └── requirements.txt
├── notifications-service/
│   ├── app.py
│   └── requirements.txt
├── reports-service/
│   ├── app.py
│   └── requirements.txt
├── frontend/
│   ├── server.py
│   ├── requirements.txt
│   └── public/
│       ├── index.html
│       ├── styles.css
│       └── app.js
└── tests/
    └── test_integration.py     # Pruebas end-to-end entre todos los microservicios
```

---

## Cómo ejecutar Centavo

Todos los servicios utilizan únicamente la biblioteca estándar de **Python 3.11+**, por lo que no requieren instalación de dependencias externas.

### Opción 1: Iniciar todo el stack con un solo comando

```bash
python run_all.py
```

Luego abre tu navegador en **http://127.0.0.1:8000**.

- **Cuenta demo preconfigurada:** `demo@centavo.app` / `demo1234` (incluye botón **"Cargar datos de ejemplo"** en el dashboard para ver gráficos y alertas de sobregasto al instante).

### Opción 2: Iniciar cada microservicio de forma independiente

En terminales separadas:

```bash
python auth-service/app.py
python transactions-service/app.py
python budgets-service/app.py
python notifications-service/app.py
python reports-service/app.py
python frontend/server.py
```

Cada servicio acepta variables de entorno (`PORT`, `DATA_DIR`, `AUTH_SERVICE_URL`, `TRANSACTIONS_SERVICE_URL`, `BUDGETS_SERVICE_URL`, `NOTIFICATIONS_SERVICE_URL`, `REPORTS_SERVICE_URL`, `JWT_SECRET`) para desplegarse de manera desacoplada.

---

## Endpoints principales por microservicio

- **`auth-service` (`:8001`):** `POST /auth/register`, `POST /auth/login`, `GET /auth/verify`, `GET /auth/me`, `PATCH /auth/me`, `GET /health`
- **`transactions-service` (`:8002`):** `GET/POST /transactions`, `PUT/DELETE /transactions/{id}`, `GET /transactions/summary`, `POST /transactions/categorize`, `GET /transactions/categories`, `GET /health`
- **`budgets-service` (`:8003`):** `GET/POST /budgets`, `PUT/DELETE /budgets/{id}`, `POST /budgets/evaluate`, `GET /health`
- **`notifications-service` (`:8004`):** `GET /notifications`, `POST /notifications/alerts`, `PATCH /notifications/{id}/read`, `POST /notifications/read-all`, `DELETE /notifications/{id}`, `GET/PUT /notifications/preferences`, `GET /health`
- **`reports-service` (`:8005`):** `GET /reports/monthly`, `POST /reports/generate`, `GET /reports/history`, `GET /reports/export.csv`, `GET /health`
- **`frontend` (`:8000`):** `GET /`, `GET /config.js`, `GET /health`

---

## Pruebas de integración end-to-end

```bash
python tests/test_integration.py
```

La suite levanta los 6 servicios en puertos aislados con bases de datos temporales y valida el flujo completo: registro → autenticación → creación de presupuestos → registro y auto-categorización de gastos → disparo automático de alertas de advertencia y sobregasto → generación de reporte automático, historial y exportación CSV.
