# Freefall for Antigravity (Windows, sin APIs externas)

Fork de [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) en la rama [`feat/antigravity-mcp`](https://github.com/patitoj/freefall/tree/feat/antigravity-mcp) empaquetado como **Plugin de Antigravity** para controlar tu escritorio de Windows usando **únicamente tu suscripción de Antigravity** (\$0 en API keys externas).

> **Cómo funciona:** Antigravity actúa como el cerebro (planifica viendo tu pantalla con `freefall_observe` y decide acciones con `freefall_act`), mientras el servidor MCP local de Freefall actúa como los ojos y manos en Windows con su *safety gate* y freno de emergencia (`Esc` dos veces).

---

## Qué agrega este fork sobre Freefall v0.3.0

1. **Modo `drive` local opt-in para MCP (`FREEFALL_MCP_LOCAL_LIVE=1`):**
   * Permite ejecutar clics, atajos y escritura reales en Windows directamente desde `freefall mcp` sin necesitar API keys externas ni la app de macOS.
   * Por defecto (sin la variable), Freefall mantiene su comportamiento upstream 100% `dry-run`.
2. **Windows UI Automation (`freefall_observe(include_ui=True)`):**
   * Inspecciona los controles interactivos visibles (`Button`, `Edit`, `MenuItem`, `TabItem`, `Hyperlink`, etc.) de la ventana activa en el monitor capturado usando `CacheRequest` nativo, **UTF-8** (acentos en español intactos) y **Per-Monitor-V2 DPI**, devolviendo centros exactos `(cx, cy)` en píxeles JPEG.
   * Nunca lee el contenido de campos de contraseña (`IsPassword`).
3. **Soporte multi-monitor (`freefall_observe(display=0|1..N)`):**
   * Devuelve siempre el monitor activo (`display`) y la lista de todos los monitores (`displays`), permitiendo cambiar de monitor en vivo (`0` = monitor bajo el cursor, `1..N` = ordenados con el principal primero).
4. **Escritura rápida y sin corrupción en Windows 11:**
   * **`VkKeyScanExW` por defecto** (arregla la repetición de caracteres `VK_PACKET` en el Bloc de notas de Windows 11 respetando el layout de teclado del sistema, con fallback UTF-16 para acentos con tecla muerta y emojis — también enviado como [PR #2493](https://github.com/walidboulanouar/freefall/pull/2493) al repo oficial).
   * **Pegado rápido preservando portapapeles (`>= 24` caracteres):** pega vía `Ctrl+V` marcando el contenido como transitorio para **no ensuciar el historial `Win+V` ni Cloud Clipboard**, restaura tu texto copiado anterior y **nunca sobrescribe imágenes ni archivos** en el portapapeles.
5. **Diálogo nativo de confirmación (`confirm_win.py`):**
   * Acciones normales fluyen sin interrupciones; acciones delicadas (`Ctrl+W`, `Alt+F4`, `Shift+Delete`, borrar, comandos shell, credenciales, pagos, enviar) muestran un `MessageBoxW` TopMost nativo (botón por defecto **No**) y restauran el foco a la ventana destino si apruebas.
6. **Aviso al terminar (`freefall_notify`):**
   * Reproduce el sonido nativo de Windows, muestra una notificación en la bandeja del sistema (sin interpolación de strings en PowerShell) y devuelve el foco al proceso `Antigravity.exe` para que sepas exactamente cuándo puedes volver a usar el mouse y el teclado.

---

## Instalación rápida en Windows (Plugin de Antigravity)

**Requisitos:** Windows 10/11 (x64), Python 3.11+ y Git.

```powershell
git clone -b feat/antigravity-mcp https://github.com/patitoj/freefall.git
cd freefall
powershell -ExecutionPolicy Bypass -File scripts\install-antigravity-plugin.ps1
```

El instalador crea `.venv`, instala `freefall`, copia el bundle `antigravity-plugin/` en `%USERPROFILE%\.gemini\config\plugins\freefall-desktop` (con MCP + Skill `freefall-desktop-control` + reglas) y apunta `mcp_config.json` directamente a `.venv\Scripts\freefall.exe`.

Luego en **Antigravity IDE / App**:
1. Recarga la ventana (**`Ctrl + Shift + P` → `Reload Window`**) o reinicia la app.
2. Si ya tenías una entrada suelta `"freefall"` en `~/.gemini/config/mcp_config.json`, elimínala para no duplicar el servidor MCP.
3. Prueba diciendo: *"Mira mi pantalla con Freefall y lista mis monitores"*.

---

## Variables de entorno opcionales

| Variable | Valor por defecto | Descripción |
|---|---|---|
| `FREEFALL_MCP_LOCAL_LIVE` | *(desactivado)* | `1` habilita `freefall_set_mode("drive")` y `freefall_notify` en sesiones MCP locales. |
| `FREEFALL_MCP_STRICT_CONFIRM` | `0` | `1` muestra el diálogo nativo de confirmación para **todos** los veredictos `confirm` (no solo acciones de alto riesgo / cierre). |
| `FREEFALL_WINDOWS_NO_PASTE` | `0` | `1` desactiva el pegado rápido por portapapeles y fuerza tipeo carácter por carácter (`VkKeyScanExW`). |

---

## Seguridad y freno de emergencia

* **Freno instantáneo:** pulsa **`Esc` dos veces** en menos de 1 segundo para activar el `KillSwitch`. Toda ejecución posterior de `freefall_act` queda bloqueada hasta re-armar explícitamente con `freefall_set_mode("drive")`.
* **Fail-closed:** si el hook de teclado (`UserInputMonitor`) no logra iniciarse, Freefall rechaza entrar en modo `drive` y vuelve a `dry-run`.
* **Takeover:** mientras corre en `drive`, no muevas el mouse ni toques el teclado; cualquier entrada tuya pausa la acción automáticamente.
* **Cero dependencias nuevas:** UI Automation, notificaciones y diálogos nativos usan únicamente Win32 (`ctypes`) y .NET integrado en Windows (con ruta absoluta a `System32\WindowsPowerShell\v1.0\powershell.exe`).

---

## Estructura del Plugin

```text
antigravity-plugin/
├── plugin.json                              # Manifiesto del plugin Antigravity
├── mcp_config.json                          # Servidor MCP "freefall-desktop"
├── README.md                                # Documentación del bundle
├── rules/
│   └── AGENTS.md                            # Guardrails de seguridad y notificación
└── skills/
    └── freefall-desktop-control/
        └── SKILL.md                         # Workflow optimizado (UIA, multi-monitor, batching)
```

---

## Correr tests localmente

```powershell
.\.venv\Scripts\python.exe -m pip install pytest==9.2.0 coverage==7.18.0
.\.venv\Scripts\python.exe -m pytest tests/test_confirm_and_paste.py tests/test_uia_and_multimonitor.py tests/test_mcp_local_live.py tests/test_notify_win.py tests/test_windows_input.py tests/test_server.py
.\.venv\Scripts\python.exe scripts/ci/gate.py pins
.\.venv\Scripts\python.exe scripts/ci/gate.py leaks
.\.venv\Scripts\python.exe scripts/ci/gate.py conflicts
```
