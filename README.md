<p align="center">
  <img src="antigravity-plugin/assets/logo.png" alt="Freefall for Antigravity" width="140">
</p>

<h1 align="center">Freefall Desktop Control for Antigravity</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4?logo=windows" alt="Windows 10/11">
  <img src="https://img.shields.io/badge/Antigravity-Plugin%20%2B%20MCP-6E40C9" alt="Antigravity Plugin + MCP">
  <img src="https://img.shields.io/badge/External%20API%20Keys-$0%20Required-10B981" alt="No external API keys">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue" alt="License: MIT"></a>
</p>

<p align="center">
  <b>Controla tu escritorio de Windows directamente desde Google Antigravity, sin pagar API keys externas.</b>
</p>

> Basado en el proyecto open-source [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) (licencia MIT), adaptado y empaquetado como **Plugin nativo de Antigravity para Windows**.  
> **Antigravity** actúa como el cerebro (usando tu plan actual) y **Freefall MCP** actúa como los ojos y manos locales en tu PC.

---

## Instalación rápida (Windows)

**Requisitos:** Windows 10/11 (x64), Python 3.11+ y Git.

```powershell
git clone https://github.com/patitoj/freefall.git
cd freefall
powershell -ExecutionPolicy Bypass -File scripts\install-antigravity-plugin.ps1
```

El instalador hace todo automáticamente:
1. Crea un entorno virtual `.venv` e instala Freefall en modo editable.
2. Instala el plugin completo en `%USERPROFILE%\.gemini\config\plugins\freefall-desktop` (**MCP + Skill + Reglas + Logo**).
3. Configura la ruta exacta de `.venv\Scripts\freefall.exe` (no necesitas tocar el `PATH` de Windows).

**Último paso:** en Antigravity IDE / App presiona **`Ctrl + Shift + P` → `Reload Window`** (o reinicia la app).

---

## Cómo usarlo en Antigravity

Una vez instalado, simplemente pídeselo en el chat normal de Antigravity. Algunos ejemplos reales:

* *"Mira mi pantalla con Freefall y dime qué ventanas y monitores tengo abiertos."*
* *"Abre la Calculadora de Windows, usa UI Automation para hacer `7 × 6` y dime el resultado."*
* *"Revisa mi segundo monitor y resúmeme qué hay en pantalla."*
* *"Abre el Bloc de notas en una pestaña nueva y escribe este texto..."*

### Qué pasa mientras trabaja
* **No toques el mouse ni el teclado** mientras está ejecutando acciones en modo `drive` (si mueves el mouse o presionas una tecla, el *takeover* pausa automáticamente la acción).
* Cuando termina, **suena un aviso nativo de Windows, aparece una notificación en la bandeja y Antigravity vuelve al frente automáticamente** (`freefall_notify`) para que sepas que ya puedes retomar el control.
* **Freno de emergencia:** pulsa **`Esc` dos veces** en menos de 1 segundo para frenar todo al instante.

---

## Funcionalidades principales

| Función | Descripción |
|---|---|
| **$0 en APIs externas** | Usa tu suscripción actual de Antigravity como planificador vía MCP (`FREEFALL_MCP_LOCAL_LIVE=1`). |
| **Windows UI Automation** | `freefall_observe(include_ui=True)` extrae botones, menús y campos con sus coordenadas exactas `(cx, cy)` usando `CacheRequest`, **UTF-8** (acentos en español intactos) y **Per-Monitor-V2 DPI**. Nunca lee contraseñas (`IsPassword`). |
| **Multi-monitor** | `freefall_observe(display=1\|2)` (`0` = monitor bajo el cursor) permite capturar y actuar en cualquier monitor. |
| **Escritura rápida y sin errores** | Usa teclas virtuales reales (`VkKeyScanExW`) para evitar corrupción en Notepad de Windows 11, y **pegado rápido por portapapeles** para textos largos (`>= 24` caracteres) que preserva tu portapapeles, no toca imágenes/archivos y se excluye del historial `Win+V`. |
| **Confirmación nativa de seguridad** | Acciones delicadas (`Ctrl+W`, `Alt+F4`, `Shift+Delete`, borrar, comandos shell, credenciales, pagos) piden confirmación con un diálogo nativo TopMost (botón por defecto **No**). |
| **Aviso de finalización** | `freefall_notify` reproduce sonido, muestra notificación en la bandeja y enfoca `Antigravity.exe`. |

---

## Variables de entorno opcionales

Puedes ajustarlas dentro del bloque `env` de `%USERPROFILE%\.gemini\config\plugins\freefall-desktop\mcp_config.json`:

| Variable | Por defecto | Efecto |
|---|---|---|
| `FREEFALL_MCP_LOCAL_LIVE` | `1` *(en el plugin)* | Habilita `freefall_set_mode("drive")` y `freefall_notify` en el MCP local. |
| `FREEFALL_MCP_STRICT_CONFIRM` | `0` | Si es `1`, pide confirmación nativa para **todas** las acciones con veredicto `confirm`. |
| `FREEFALL_WINDOWS_NO_PASTE` | `0` | Si es `1`, desactiva el pegado rápido por portapapeles y tipea carácter por carácter. |

---

## Estructura del plugin

```text
antigravity-plugin/
├── plugin.json                              # Manifiesto y metadata del plugin
├── mcp_config.json                          # Servidor MCP local ("freefall-desktop")
├── assets/
│   └── logo.png                             # Ícono 512x512 transparente
├── rules/
│   └── AGENTS.md                            # Reglas de seguridad y notificación obligatoria
└── skills/
    └── freefall-desktop-control/
        └── SKILL.md                         # Workflow optimizado (UIA, multi-monitor, batching)
```

---

## Desarrollo y tests

```powershell
.\.venv\Scripts\python.exe -m pip install pytest==9.2.0 coverage==7.18.0
.\.venv\Scripts\python.exe -m pytest tests/test_confirm_and_paste.py tests/test_uia_and_multimonitor.py tests/test_mcp_local_live.py tests/test_notify_win.py tests/test_windows_input.py tests/test_server.py
```

---

## Créditos y licencia

* Licencia **MIT** — ver [LICENSE](LICENSE).
* Proyecto original: [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) (la documentación original de macOS/CLI sigue disponible en el repositorio upstream).
