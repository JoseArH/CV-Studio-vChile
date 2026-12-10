# CV Studio — Acero & Corte Láser

## ⬇️ Descargar e instalar en Windows (1 clic)

[![Descargar CV Studio para Windows](https://img.shields.io/badge/⬇_Descargar_CV_Studio_(Windows_.exe)-06b6d4?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/JoseArH/CV-Studio-vChile/raw/main/CV_Studio_Instalador.exe)

1. **Haz clic en el botón de arriba** para descargar directamente **`CV_Studio_Instalador.exe`** (un solo archivo, sin descomprimir nada).
2. **Haz doble clic en `CV_Studio_Instalador.exe`** y pulsa **Instalar ahora**.
   - *Nota:* Si Windows muestra la pantalla azul *"Windows protegió su PC"* por ser un ejecutable nuevo sin firma comercial, pulsa **Más información → Ejecutar de todas formas**.
3. En segundos quedará un único icono **CV Studio** en tu Escritorio y Menú Inicio (después puedes borrar `CV_Studio_Instalador.exe` sin problema).

> **Actualizaciones automáticas:** Cuando haya una versión nueva, aparecerá un aviso discreto en la esquina del programa para actualizar con 1 clic, **conservando siempre tu currículum, fotos y archivo `.env` privado**.

---

Aplicación web **100 % local** (Python + Flask) para editar tu currículum una sola vez y exportar **dos PDFs con 1 clic**:

1. `CV_01_ATS_<Nombre>.pdf` — formato lineal limpio optimizado para filtros ATS, texto 100 % seleccionable y enlaces clickeables.
2. `CV_02_Visual_<Nombre>.pdf` — diseño editorial con foto encuadrada, QR vectorial opcional, **20 paletas**, **12 plantillas de diseño** y auto-layout adaptativo.

Todo se ejecuta en tu equipo: sin CDN, sin cuentas y sin enviar datos a internet. La única red que usa es el navegador instalado (para imprimir a PDF) y, si lo activas, tu **servidor de IA local** (Ollama / LM Studio / llama.cpp).

---

## Novedades de la versión v3.0.0

| Mejora | Qué aporta |
|---|---|
| **Enrutador Multi-IA y claves propias (BYOK)** | Rotación inteligente entre proveedores gratuitos (**SenseNova, Mistral AI, OpenRouter** con 3 modelos gratuitos de distintos laboratorios y **Groq**) con respaldo automático ante límites de tasa (`429/503`). Permite además ingresar tus propias API keys gratis desde **Más → Mis Claves de IA** (guardadas solo en tu `.env` local) para habilitar las funciones avanzadas sin depender de terceros. |
| **Higiene y estrategia de CV chileno** | El Auditor ATS ahora detecta RUT, dirección exacta con calle/número (basta comuna + ciudad), datos personales obsoletos, experiencia > 15 años, advertencias de 2 columnas para filtros automáticos y cuenta con frases multi-rubro ampliadas (no sesgadas a un solo sector). |
| **Vista Robot + ATS Semántico IA** | Muestra exactamente el texto plano extraído de tu PDF tal como lo lee un sistema ATS, permite traer la descripción completa desde la URL de la oferta y compara brechas semánticas/sinónimos con IA. |
| **CV adaptado en 1 clic por oferta (`✨ Adaptar PDF`)** | Reordena habilidades, ajusta el titular/resumen e integra palabras clave reales de la vacante en un PDF adaptado al instante, **sin modificar tu CV maestro** (con opción de aplicar cambios si te convence). |
| **Central de Empleos (CRM + Timing + Bolsas + Radar)** | Seguimiento Kanban/tabla de postulaciones con tasa de respuesta, indicador estratégico de ventana **Dom–Jue / Cola Domingo**, acceso directo a **17 bolsas corporativas chilenas** (minería, banca, retail, consumo, telecom) y **Radar Regional** para comparar oportunidades en otras ciudades/regiones. |
| **Búsqueda laboral inteligente y UX refinada** | Filtro de antigüedad por defecto en **14 días** (`24h \| 3d \| 7d \| 14d`, máximo `+7` días en excepciones destacadas), semáforo de distancia en km, ordenamiento guardado (**Compatibilidad, Más recientes, Score estratégico**), contador **`Hace X días`** con tooltip sutil mostrando la fecha real al pasar el mouse, tooltips explicativos en acciones clave y **memoria de tamaño/maximización de ventana**. |
| **Kit de Postulación, Simulador de Entrevista y Comparador** | Genera en segundos mensaje breve de contacto, correo y pitch (`💬 Kit`), prepara preguntas técnicas/RRHH con respuestas sugeridas (`Simular Entrevista`) y compara hasta 3 ofertas ponderando sueldo, cercanía y compatibilidad. |

### Destacado de versiones anteriores (v2.x)

| Mejora | Qué aporta |
|---|---|
| **20 paletas de color** | Galería visual en *Apariencia*: 3 paletas originales + 17 adicionales (entre ellas Cobalto Real & Oro Viejo, Esmeralda & Latón, Nórdico Hielo & Pizarra, Espresso & Crema, Carbón & Carmesí Suizo, Oliva & Salvia Clara, Marino & Coral Moderno, Petróleo & Mostaza y Perla & Índigo Ejecutivo). Aplican al CV Visual; el ATS se mantiene neutro. |
| **12 plantillas de diseño (layout con foto)** | Además del color, cambia la **disposición** del CV Visual: Adaptativo (mantiene Formación Académica en el área blanca derecha), Clásico lateral, Lateral derecho, Lateral nórdica clara, Banner horizontal, Cabecera centrada, Banda editorial, Editorial clara, Ejecutivo 2 columnas (64/36), Línea de tiempo moderna, Modular técnico (cajetín CAD) y Compacto 2 columnas (57/43). |
| **15 tipografías recomendadas, ordenadas #1 a #15** | Menú desplegable + galería que cambian la fuente de **todo el documento, en ambos PDFs** con normalización óptica automática: **#1 Calibri, #2 Arial, #3 Segoe UI, #4 Georgia, #5 Cambria, #6 Garamond, #7 Times New Roman, #8 Verdana, #9 Trebuchet MS, #10 Tahoma, #11 Palatino Linotype, #12 Candara, #13 Corbel, #14 Book Antiqua, #15 Century Gothic**. |
| **Portabilidad automática entre PCs** | Copia y pega la carpeta completa en otro Windows con Python 3.10+: `sistema\Iniciar_App_CV.bat` detecta Python (incluso fuera del PATH), repara `.venv` si proviene de otro equipo e instala automáticamente las librerías faltantes (offline desde `vendor\wheels` o en línea vía PyPI). |
| **Layout armonizado en ambos CV** | Ritmo vertical unificado, espaciados y alineaciones revisadas: se eliminó la línea que quedaba pegada a la foto, se equilibraron las columnas, se alinearon las viñetas y se ajustó el CV ATS para que ambos se lean con el mismo criterio. |
| **Tema claro / oscuro / sistema** | La interfaz de edición tiene tema claro y oscuro completos (botón ☀/☾ en la barra superior o `Ctrl+Shift+T`). La preferencia se guarda y se aplica antes del primer pintado. Los PDFs no cambian con el tema. |
| **IA local integrada** | Detecta automáticamente Ollama, LM Studio, llama.cpp u otro servidor OpenAI-compatible; puedes elegir proveedor y modelo en *IA Local*. Dos botones junto a «Generar Ambos PDFs»: **Traducir** y **Sugerencias**. |
| **Traducción ES → EN inteligente** | La IA traduce solo lo que cambió desde la última traducción (hashes por campo) y escribe **únicamente** la capa inglesa: tu texto base en español nunca se modifica. |
| **Sugerencias y mejoras** | La IA analiza tu CV (preset e idioma activos, y opcionalmente una oferta laboral), puntúa 0–100, detecta hallazgos, propone titular/resumen y palabras clave ausentes; puedes aplicar las propuestas con confirmación y deshacer. |
| **Verificación de integridad del PDF** | Tras exportar, la app comprueba que todo el texto esperado esté realmente en cada PDF y avisa si algo se recortó (protege especialmente al cambiar de fuente o paleta). |
| **Datos más seguros** | Validación de estructura al guardar/importar/restaurar, recuperación desde el último respaldo válido si el JSON se corrompe, respaldos semánticos antes de acciones destructivas y guardado sin saturar el historial. |
| **Endurecimiento local** | Solo se permiten endpoints de IA en loopback o red privada (salvo `CV_AI_ALLOW_REMOTE=1`), sin redirecciones HTTP, y bloqueo de `Host`/`Origin` ajenos cuando la app escucha en `127.0.0.1`. |

---

## Inicio rápido

1. Haz doble clic en **`CV Studio`** (el icono azul/naranja de la raíz o tu Escritorio). Se abre en su propia ventana de aplicación (Edge/Chrome en modo `--app`, sin consola ni scripts VBS) y al cerrarla se detiene el servidor. Además, mientras el servidor esté activo verás el icono de **CV Studio** en la bandeja del sistema de Windows (junto al reloj, esquina inferior derecha) para reabrir la app, abrir la carpeta de PDFs o **cerrar CV Studio y detener el servidor** cuando quieras liberar memoria RAM. Si el acceso directo falla tras mover la carpeta, ejecuta `sistema\Crear_Acceso_Directo.bat`. Alternativas: `sistema\Iniciar_App_CV.bat` (con consola), `python app.py --browser-tab` (pestaña normal) o `python app.py --no-tray` (sin icono de bandeja).
2. Se abrirá `http://127.0.0.1:5050` en tu navegador.
3. Edita tus datos, prueba presets, cambia entre **ES / EN**, elige paleta y fuente en **Apariencia**.
4. Pulsa **`Generar Ambos PDFs`**: los dos archivos se actualizan en esta carpeta.

> Si tenías la app abierta antes de esta actualización, **ciérrala y vuelve a abrir `sistema\Iniciar_App_CV.bat`**: el backend nuevo (rutas de IA, validación y verificación de PDF) solo se carga al reiniciar el servidor.

Requisitos: Windows con **Microsoft Edge o Google Chrome** (para exportar los PDFs) y **Python 3.10+**.

```bat
python -m pip install -r requirements.txt
python app.py --no-browser
```

---

## IA local: traducción y sugerencias

### 1. Conecta tu IA

En la pestaña **IA Local**:

1. Pulsa **↻ Detectar**: la app busca servidores locales en paralelo.
2. Elige **Proveedor** (Ollama, LM Studio, llama.cpp u otro OpenAI-compatible) y **Modelo**.
3. Ajusta el endpoint si hace falta y pulsa **Probar conexión**.
4. Pulsa **Guardar ajustes**.

Proveedores soportados por defecto:

| Proveedor | Endpoint por defecto | Cómo activarlo |
|---|---|---|
| **Ollama** (recomendado) | `http://127.0.0.1:11434` | Instalar desde ollama.com; `ollama pull qwen3-vl:4b-instruct` (o un modelo más pequeño para respuestas rápidas) |
| **LM Studio** | `http://127.0.0.1:1234/v1` | Activar *Developer → Local Server* |
| **llama.cpp server** | `http://127.0.0.1:8080/v1` | `llama-server -m modelo.gguf` |
| **Otro** | configurable | Cualquier servidor OpenAI-compatible |

> **Velocidad:** en equipos sin GPU dedicada, un modelo pequeño (1–2 B de parámetros) responde en segundos; un modelo de 4 B o más puede tardar varios minutos en un análisis largo. La app muestra el progreso y permite cambiar de modelo cuando quieras. Con este equipo (i5 + Iris Xe, 11,8 GB) probamos `qwen3-vl:4b-instruct`: un lote de traducción tarda ~10–80 s y un análisis de sugerencias completo ~2–4 min.

### 2. Botón «Traducir»

- Compara tu texto base en español con la última traducción guardada y detecta **solo los cambios pendientes**.
- Envía los textos por lotes a la IA, con deduplicación (un mismo texto se traduce una vez) y reintentos.
- Escribe el resultado **solo** en `translations.en`; tu español queda intacto.
- Puedes **Re-traducir todo** si quieres regenerar la capa inglesa completa.
- Al terminar puedes ver el CV en inglés para revisarlo.

### 3. Botón «Sugerencias»

- Analiza el CV del preset e idioma activos y devuelve: puntuación global, veredicto, fortalezas, hallazgos priorizados (alta/media/baja), *quick wins*, palabras clave ausentes, titular y resumen propuestos y un consejo ATS.
- Opcionalmente pega una oferta laboral para enfocar el análisis en esa vacante.
- Las propuestas de titular y resumen se pueden aplicar con un clic (con confirmación y `Ctrl+Z` para deshacer).

### 4. Privacidad

- La app solo habla con las URLs configuradas en *IA Local*.
- Por defecto **solo acepta servidores en tu equipo o en tu red local** (127.0.0.1, localhost, 10.x, 192.168.x, 172.16–31.x). Para un servidor remoto hay que arrancar la app con `set CV_AI_ALLOW_REMOTE=1`.
- No se envían ni se guardan claves de API. No se envía la fotografía ni datos que no sean el texto del CV.

---

## Capacidades del núcleo

- **Auto-Layout Adaptativo en 4 niveles:** componentes elásticos (estilo de habilidades, columnas de educación), migración inteligente entre zonas, cambio automático a **Banner Industrial Superior** (+35 % de ancho útil) y paginación multipágina real sin recortes ni encabezados huérfanos.
- **Fuente única de verdad (`data/cv_master.json`):** las habilidades editadas se sincronizan automáticamente en el CV Visual y en las categorías del CV ATS.
- **Presets por postulación:** *Perfil Integral*, *Manufactura, Chapa Metálica y DFM*, *Automatización CAD & Dev Full-Stack* (o crea los tuyos).
- **Auditor ATS & Comparador de Ofertas:** inspecciona el texto real extraído del PDF ATS y mide la cobertura de palabras clave frente a un aviso de empleo.
- **Respaldos automáticos:** copias históricas en `data/backups/` restaurables con 1 clic; se crean al menos cada 90 s durante la edición y **siempre** antes de borrar secciones/ítems/habilidades/presets, importar o restaurar.
- **Importación:** desde Excel legado (`.xlsx`) o desde un respaldo JSON.

---

## Estructura del proyecto

```
Curriculum/
├─ app.py                     Servidor Flask y API (incluye /api/ai/*)
├─ CV Studio.lnk             Lanzador (doble clic, con icono)
├─ sistema/                  Lanzadores, icono y scripts de Windows
├─ requirements.txt           Dependencias de ejecución
├─ requirements-dev.txt       Dependencias de la suite de tests
├─ data/
│  ├─ cv_master.json          Fuente única de verdad del CV
│  ├─ assets/foto.jpg         Fotografía
│  └─ backups/                Historial de respaldos
├─ services/
│  ├─ storage.py              Persistencia, validación, presets, respaldos
│  ├─ bootstrap_env.py        Detección e instalación automática de librerías
│  ├─ local_ai.py             Puente con Ollama / OpenAI-compatible
│  ├─ pdf_exporter.py         Export headless + verificación de integridad
│  ├─ ats_analyzer.py         Auditoría ATS y matcher de ofertas
│  ├─ image_processor.py      Recorte/zoom de la foto
│  └─ qr_svg.py               QR vectorial en Python puro
├─ templates/                 Editor y hoja de impresión
├─ static/css/                cv_print.css (CV + plantillas) y app.css (UI/temas)
├─ static/js/                 cv_renderer.js (layout) y app.js (editor/IA)
├─ tests/test_suite.py        Suite de pruebas
└─ docs/AUDITORIA.md          Auditoría técnica y estado de correcciones
```

---

## Pruebas

```bat
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/test_suite.py -q
```

- **22 pruebas** (7 originales + 15 nuevas), en ~35 s.
- Requieren Windows con Edge o Chrome (los tests de exportación abren el navegador headless).
- **No** requieren Ollama: la IA se prueba con endpoints falsos (servidor apagado → error legible) y la lógica de planificación/hashes es pura.
- Cubren: QR real, presets/idiomas, foto, matcher ATS, export dual, estrés multipágina, EN + QR, catálogo de 11 paletas/13 fuentes, validación de datos, throttling de respaldos, plan de traducción, allowlist de endpoints, export con 3 paletas/fuentes nuevas verificando que no haya recortes.

---

## Seguridad y datos personales

- La app escucha solo en `127.0.0.1` por defecto y valida `Host`/`Origin` para bloquear DNS rebinding/CSRF cuando está en loopback.
- Si abres la app a la LAN con `--host 0.0.0.0`, la app avisa: no tiene autenticación.
- `data/` (CV, foto, respaldos) y los PDFs están excluidos en `.gitignore`: no los publiques en un repositorio.
- El navegador headless usa un perfil temporal y se limpia al terminar.

---

## Solución de problemas

| Problema | Solución |
|---|---|
| «No se detectó Edge/Chrome» | Instala Edge o Chrome (el export usa su modo headless). |
| La IA aparece «sin conexión» | Arranca Ollama (`ollama serve`) o el servidor de LM Studio, pulsa **↻ Detectar** y **Probar conexión**. |
| La IA tarda mucho | Usa un modelo más pequeño (1–2 B) para traducciones rápidas; los 4 B+ dan más calidad pero son lentos sin GPU. |
| «El archivo está abierto en otro programa» | Cierra el PDF en el visor y vuelve a exportar. |
| Quiero una paleta/fuente que no está | Añádela al catálogo (ids en `cv_renderer.js`, colores en `cv_print.css`) y a `PALETTE_IDS`/`FONT_IDS` de `storage.py`; hay tests de consistencia. |
| Quiero recuperar una versión anterior | Botón **Respaldos** → historial con fecha; también puedes importar un JSON exportado. |

---

## Capturas

| Editor en oscuro | Editor en claro |
|---|---|
| ![Editor tema oscuro](docs/capturas/cv_ui_oscuro.png) | ![Editor tema claro](docs/capturas/cv_ui_claro.png) |

| Apariencia: 11 paletas y 13 fuentes | IA local: proveedor, modelo y estado |
|---|---|
| ![Apariencia](docs/capturas/cv_ui_apariencia.png) | ![IA local](docs/capturas/cv_ui_ia_local.png) |

| Las 11 plantillas de paleta aplicadas al CV Visual | Las 7 plantillas de diseño (layout con foto) |
|---|---|
| ![Paletas](docs/capturas/cv_paletas_11.png) | ![Plantillas de diseño](docs/capturas/cv_plantillas_7.png) |

| Las 10 tipografías recomendadas, en orden | Selector con ranking y detección |
|---|---|
| ![Fuentes](docs/capturas/cv_fuentes_muestra.png) | ![Apariencia](docs/capturas/cv_ui_apariencia.png) |

| CV ATS en inglés (traducido por IA local) | CV Visual en inglés |
|---|---|
| ![ATS EN](docs/capturas/cv_en_ats_pagina1.png) | ![Visual EN](docs/capturas/cv_en_visual_pagina1.png) |

Más detalle técnico, hallazgos y roadmap en [`docs/AUDITORIA.md`](docs/AUDITORIA.md).
