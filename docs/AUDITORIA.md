# Auditoría técnica — CV Studio (Acero & Corte Láser)

- **Proyecto:** aplicación Flask local para editar un currículum y exportar 2 PDFs (ATS + Visual) con auto-layout adaptativo.
- **Ruta auditada:** `C:\Users\Lenovo\Desktop\Curriculum`
- **Rol de la auditoría:** revisión de código y arquitectura, solo lectura.
- **Fecha / corte de lectura:** 2026-11-23, **10:08–10:20 (America/Santiago)**.
- **Método:** lectura completa de los archivos listados en el encargo + inspección de metadatos de archivos (mtime/tamaño) para distinguir lo estable de lo que estaba cambiando en paralelo. **No se ejecutó la aplicación ni la suite de tests** (restricción explícita del encargo). El baseline declarado es **7 tests pasando**; este audit no lo re-verificó en ejecución.
- **Único archivo creado/modificado por esta auditoría:** `docs/AUDITORIA.md`. No se tocó el resto del proyecto.

> **Cómo leer las citas.** El proyecto estaba siendo modificado por otro agente durante esta auditoría. Se usa esta convención:
>
> - `(estable)` = archivo no modificado durante la lectura (mtime ≤ 09:50). Citas y líneas son confiables para el estado auditado.
> - `(snapshot 10:1x)` = archivo en reedición activa en el momento del corte. Las líneas citadas se verificaron en ese snapshot y **pueden haberse desplazado** cuando se lea este documento.
>
> Al cierre del documento, `static/js/app.js` seguía creciendo (59,7 KB a las 10:14 → 93,7 KB a las 10:16) y **no era un árbol ejecutable**: el HTML ya declaraba pestañas, galería de paletas, selector de fuentes, tema y modales de IA, mientras el backend aún no exponía rutas de IA y el JS estaba en plena reescritura. **Eso era cierto hasta las 10:16; a las 10:18–10:20 aterrizaron `services/local_ai.py`, las rutas `/api/ai/*` y la migración en `storage.py` — ver adenda §0.1.** El estado en vuelo se trata en el **§8**, no como defecto congelado del baseline.

---

## 0. Snapshot de archivos auditados

| Archivo | mtime | Bytes | Estado en el corte |
|---|---|---|---|
| `app.py` | 09:25 | 12.434 | estable |
| `services/storage.py` | 09:20 | 39.616 | estable |
| `services/pdf_exporter.py` | 09:22 | 8.380 | estable |
| `services/ats_analyzer.py` | 09:22 | 12.395 | estable |
| `services/image_processor.py` | 09:21 | 3.946 | estable |
| `services/qr_svg.py` | 09:22 | 13.150 | estable |
| `services/__init__.py` | 09:19 | 63 | estable |
| `templates/index.html` | 10:12 | 31.005 | en edición (snapshot 10:12) |
| `templates/print_sheet.html` | 09:25 | 870 | estable |
| `static/css/cv_print.css` | 10:11 | 26.072 | en edición (snapshot 10:11) |
| `static/css/app.css` | 10:13 | 40.740 | en edición (snapshot 10:13) |
| `static/js/cv_renderer.js` | 10:11 | 55.296 | en edición (snapshot 10:11) |
| `static/js/app.js` | 10:14–10:16 | 59.703 → 90.126 | **reescritura activa** |
| `data/cv_master.json` | 09:50 | 23.061 | estable |
| `tests/test_suite.py` | 09:30 | 15.505 | estable |
| `requirements.txt` | 09:28 | 58 | estable |
| `README.md` | 09:28 | 2.490 | estable |
| `Iniciar_App_CV.bat` | 09:28 | 445 | estable |
| `data/backups/` | 09:33–09:49 | 8 respaldos | artefacto de uso/tests previos |
| `data/assets/foto.jpg` | 08:50 | 10.864 | dato personal local |

**Nota importante sobre el encargo:** el enunciado describía el baseline (3 paletas, `"Segoe UI"` fija, sin IA, UI solo oscura). En el corte ya existían **11 paletas y 13 tipografías en CSS**, catálogo de paletas/fuentes en `cv_renderer.js`, tokens de tema claro/oscuro en `app.css` y el andamiaje HTML/JS de IA local. Por eso el documento separa: **§2–§10 auditan el núcleo estable** (backend, persistencia, export, render, tests) y **§8 audita el estado y los riesgos de las mejoras en curso**.

### 0.1 Adenda post-corte (10:18–10:20) — el backend de IA y la migración aterrizaron al cerrar el documento

Entre las 10:18 y las 10:20, mientras se redactaba este documento, el equipo paralelo **integró el backend de IA y la migración de datos**. Esto actualiza (no invalida) §8.5 y algunos hallazgos:

- **`services/local_ai.py` (10:19:50, 38.895 B, nuevo)**: proveedores Ollama/LM Studio/llama.cpp/custom, descubrimiento con caché, `chat`/`chat_json`, parseo tolerante de JSON (incluye fences), plan de traducción por hashes (`build_translation_plan`), `translate_chunk`, `suggest`, errores tipados `LocalAIError`.
- **`app.py` (10:18:47, 16.899 B)**: nuevas rutas `POST /api/ai/status` (273), `/api/ai/test` (283), `/api/ai/translate/plan` (294), `/api/ai/translate/chunk` (312), `/api/ai/suggest` (349); validan lote ≤120 entradas y truncan cada texto a 4.000 caracteres (315-338); devuelven 400/502/500 coherentes. **Al cierre del documento no se verificó la coincidencia exacta de nombres/rutas con lo que invoca `app.js`** (el JS seguía creciendo: 93,7 KB a las 10:16) — primer punto del checklist §8.7.
- **`services/storage.py` (10:18:25, 44.189 B)**: aparece `apply_defaults()` (99-165) con `default_layout/default_ui/default_ai`, migración en memoria al cargar (839-846) y al guardar (884-887), `version` subida a 2 (164). **Mitiga parcialmente P1-01** (normaliza tipos de primer nivel: `layout`, `ui`, `ai`, `sections`, `skills`, `presets`, `translations.en`), pero **no valida el interior de secciones/ítems ni envuelve `json.load` en try/recuperación**, así que P1-01 sigue vigente en su parte crítica (un `sections` con `items` no-lista puede seguir rompiendo `resolve_cv`, y un JSON corrupto sigue sin fallback).
- **`requirements.txt` (10:18:58)**: añadido `requests>=2.31.0` (línea 5), coherente con `local_ai.py`. Sigue faltando el grupo de test (`pytest`, `cv2`, `numpy`) → P2-05 se mantiene.
- **`static/js/app.js`**: 93,7 KB a las 10:16 y en edición; no se re-auditó su estado final.
- **Agravante confirmado de P2-12 (ahora material)**: `_clean_endpoint` (`services/local_ai.py:103-109`) **solo normaliza el esquema**; no restringe host ni IP y el endpoint llega desde el cuerpo de cada request (`app.py:261-263` + `normalize_settings`, `local_ai.py:75-100`). Con el backend ya vivo, un JSON importado o una página en el mismo origen puede apuntar `/api/ai/*` a un servidor remoto y el CV (PII) saldría del equipo. Además `requests` sigue redirecciones por defecto. **Recomendación prioritaria:** allowlist loopback por defecto (`127.0.0.1`/`localhost`, puertos de los proveedores), confirmación explícita para hosts no-loopback, `allow_redirects=False`, y tests que rechacen endpoints externos. Si la app se va a exponer o a importar JSON no confiable, tratar P2-12 como P1.
- El resto de hallazgos (P1-02 respaldos, P1-03 verificación del PDF, P2-01..P2-14, P3) no cambiaron con esta integración; la suite (`tests/test_suite.py`, 09:30) **sigue sin cubrir ninguna de las mejoras ni las rutas `/api/ai/*`**.

### Escala de severidad usada

| Nivel | Criterio |
|---|---|
| **P1** | Riesgo de pérdida/corrupción de datos del CV o de datos personales, indisponibilidad del programa, o un PDF incorrecto que puede llegar a un reclutador. Corregir antes de cerrar la iteración. |
| **P2** | Defecto relevante con workaround, riesgo de privacidad/seguridad local, rendimiento perceptible o deuda que ya está provocando regresiones. Siguiente iteración. |
| **P3** | Pulido, consistencia, documentación y mejoras incrementales. No bloquea el uso. |

---

## 1. Resumen ejecutivo

**Estado general.** El núcleo del programa (Flask + JSON único + resolución de presets/idiomas + export headless + auditoría ATS) está bien pensado para una app local de un solo usuario: escritura atómica del JSON, respaldos, cabeceras seguras al inyectar payload en el HTML de impresión, generación de QR en Python puro sin dependencias, exportación de los dos PDFs en paralelo con perfiles temporales de Chromium y una suite de integración end-to-end que valida lo más difícil (1 página, links, orden de lectura, multipágina sin recortes, EN, QR). Es un programa **funcional y por encima de la media** de una herramienta personal.

**Riesgo principal.** El punto débil no es el render: es la **integridad y recuperabilidad del JSON fuente única**. No hay validación de esquema al escribir/importar/restaurar ni recuperación ante un JSON válido pero mal tipado; un único payload puede dejar la app inutilizable y, aunque existan backups en disco, la UI no puede cargarse para restaurarlos. En segundo lugar, el historial de respaldos se consume a velocidad de tecleo (25 snapshots cada ~350 ms), lo que en la práctica anula la promesa de "respaldos automáticos" del README. En tercer lugar, no hay verificación de integridad del PDF exportado: si la métrica cambia (por ejemplo, con el nuevo selector de tipografías), el recorte es silencioso (`overflow: hidden`), y el primer aviso sería un reclutador.

**Riesgo de la iteración en curso.** Las mejoras (paletas, tema claro/oscuro, tipografías, IA local) estaban **a medio integrar** al corte: el frontend ya las declara, pero `app.py` no expone rutas de IA, `app.js` estaba en reescritura y `data/cv_master.json` no contiene aún `fontFamily`/`ui`/`ai`. El riesgo no es conceptual sino de **contrato entre capas**: IDs de UI sin binding, funciones JS referenciadas y no definidas, endpoints invocados y no implementados, y configuración de IA que nacería dentro del JSON del CV (importable), lo que abre un vector de SSRF/exfiltración de datos personales si el backend confía en ella.

**Veredicto.** **Aprobado con reservas para uso personal.** Es una herramienta sólida y ya resuelve el flujo completo con tests que prueban lo esencial. **No está lista para distribuirse a terceros, publicarse en un repo ni para usarse con un JSON de origen no confiable** hasta cerrar los P1 (validación/recuperación, respaldos, verificación de export) y el checklist de integración del §8.7. El baseline "7 passed" sigue siendo válido como red de seguridad del núcleo, pero **no cubre ninguna de las 4 mejoras nuevas**.

---

## 2. Arquitectura y flujo de datos

### 2.1 Componentes

| Capa | Archivos | Responsabilidad |
|---|---|---|
| Servidor | `app.py` | Rutas Flask, caché temporal de estados sin guardar, validación mínima de entrada, orquestación de export/auditoría. |
| Dominio/persistencia | `services/storage.py` | Fuente única (`data/cv_master.json`), resolución `master → CV` (idioma + preset), backups atómicos, importador Excel. |
| Export PDF | `services/pdf_exporter.py` | Lanzar Edge/Chrome headless `--print-to-pdf`, post-procesar metadatos con PyMuPDF, telemetría del PDF, abrir archivos. |
| Auditoría ATS | `services/ats_analyzer.py` | Extraer texto/links/fuentes del PDF, checks editoriales/estructurales, matcher de oferta laboral. |
| Imagen | `services/image_processor.py` | Inspección, orientación EXIF, recorte/zoom a data-URI JPEG, reemplazo de `foto.jpg`. |
| QR | `services/qr_svg.py` | QR ISO/IEC 18004 en Python puro (byte mode, ECC M, versiones 1–10) como SVG vectorial. |
| UI editor | `templates/index.html`, `static/css/app.css`, `static/js/app.js` | Editor por pestañas, preview en vivo, telemetría, modales, autosave. |
| Renderer compartido | `static/js/cv_renderer.js`, `static/css/cv_print.css` | Motor de auto-layout y render DOM del CV Visual y ATS. Se usa **en el editor y en el navegador headless**. |
| Plantilla de impresión | `templates/print_sheet.html` | Documento mínimo que inyecta el payload resuelto y ejecuta `CVRenderer.render`. |
| Datos | `data/cv_master.json`, `data/assets/`, `data/backups/` | CV completo, foto, historial. |
| Pruebas | `tests/test_suite.py` | 7 tests unitarios/integración/estrés con servidor Flask real + Edge. |

### 2.2 Rutas Flask (`app.py`, estable)

| Método | Ruta | Línea | Función |
|---|---|---|---|
| GET | `/` | 88 | Editor SPA. |
| GET | `/print/<variant>` | 93 | Documento de impresión (`ats`/`visual`), acepta `token` de estado temporal. |
| GET | `/api/cv` | 123 | `master` + foto + QR + respaldos + disponibilidad de navegador + nombres de PDF esperados. |
| PUT | `/api/cv` | 152 | Autosave del `master`. Validación: solo presencia de `personal` y `sections`. |
| POST | `/api/export` | 165 | Guarda el `master` recibido, resuelve y exporta los 2 PDFs. |
| POST | `/api/photo` | 206 | Subida de foto (JPEG normalizado), escribe `foto.jpg` y actualiza el master. |
| POST | `/api/photo/preview` | 228 | Re-recorte para sliders. |
| POST | `/api/qr` | 236 | Genera SVG del QR. |
| POST | `/api/ats-audit` | 249 | Renderiza el ATS en headless, lo audita, compara oferta. |
| POST | `/api/import/xlsx` | 282 | Importador legado Excel. |
| GET | `/api/export/json` | 307 | Descarga del JSON máster. |
| POST | `/api/import/json` | 318 | Importación de JSON. |
| GET | `/api/backups` | 340 | Lista respaldos. |
| POST | `/api/backups/<filename>/restore` | 345 | Restaura un respaldo. |

### 2.3 Flujo de datos y "render dual"

La aclaración importante: **no hay dos motores de render**. Flask **no** compone el HTML del CV. El flujo es:

```
data/cv_master.json
      │  load_master_data()                     (storage.py:711)
      ▼
master (ES base + translations.en + presets + layout)
      │  resolve_cv(master, preset, lang)       (storage.py:784)
      ▼
CV resuelto (personal traducido, secciones ordenadas/filtradas, skills visibilidad)
      ├── GET /api/cv ─────────────► app.js resolveClientCv() ──► CVRenderer.render()  [preview en editor]
      └── GET /print/<variant> ────► payload JSON ──► CVRenderer.render()  [headless Edge] ──► PDF
```

- En **preview**, `app.js` replica la resolución en cliente (`resolveClientCv`, `static/js/app.js` snapshot 10:14 líneas 223–327; baseline 09:28 líneas 69–170) y renderiza en `#stage-visual` / `#stage-ats`.
- En **export**, el servidor resuelve de nuevo con `resolve_cv` y entrega un payload al mismo `cv_renderer.js`, que corre dentro de Edge headless (`services/pdf_exporter.py:67-98`).
- Por tanto, "WYSIWYG" depende de que **la resolución Python y la resolución JS sean equivalentes** y de que el CSS del preview sea el mismo que el de impresión. El preview carga `cv_print.css` + `app.css`; la hoja de impresión **solo** `cv_print.css` (`templates/print_sheet.html:6` vs `templates/index.html:24-25`). Es una dependencia real que hay que vigilar (ver P2-04).

**Resolución por idioma/preset** (`services/storage.py:784-913`):
1. `activeLanguage` (`es`/`en`) y `activePresetId`; si el preset no existe cae al primero (795-799).
2. Traducciones solo si `lang != "es"` (800): los textos base en español permanecen intactos y EN vive en `translations.en`.
3. `personal`, `qr.label`, títulos/ATS/ítems/bullets de secciones y campos de skills se sobrescriben con la capa EN (802-841).
4. Overrides del preset: titular/resumen (843-859; en EN se prefiere `translations.presets[preset]`), merge de `layout` (861-862), secciones deshabilitadas, orden de secciones (864-885), visibilidad de skills (887-901).

### 2.4 Export de los dos PDFs

`services/pdf_exporter.py:211-253`:
1. `build_export_filenames` (56-64) genera `CV_01_ATS_<Nombre_Apellido>.pdf` y `CV_02_Visual_...` (sufijo `_EN` si idioma EN).
2. Lanza **en paralelo** dos renders headless (`ThreadPoolExecutor(max_workers=2)`, 235-242), cada uno con su propio `--user-data-dir` temporal (76-98) y timeout de 35 s.
3. Post-procesa cada PDF: metadatos limpios (`title`, `author`, `subject`, `keywords`, `creator`), `garbage=3`, `deflate` (101-144).
4. Escribe a un temporal hermano y hace `os.replace` atómico; si el archivo final está abierto en un visor, devuelve un `PermissionError` con mensaje en español (131-142). `app.py:200-201` lo traduce a HTTP 409.
5. Devuelve telemetría por PDF (páginas, tamaño de página, links, fuentes, tamaño, caracteres de texto) y, si `openAfterExport`, abre ambos (246-248).

### 2.5 Auditoría ATS

`app.py:249-279`: guarda el `master` en una caché temporal con token UUID (TTL 120 s, `app.py:52-68`), construye `http://<host>/print/ats?...&token=...`, renderiza a un PDF temporal, extrae con PyMuPDF y produce:
- checks de texto extraíble (≥150 caracteres), links `mailto:`/`tel:`/`http`, shorteners, orden cronológico inverso, viñetas >260 caracteres, número de páginas (`services/ats_analyzer.py:97-216`);
- *job matcher* con stopwords ES/EN, frases de dominio y cobertura de keywords (`services/ats_analyzer.py:219-309`).

### 2.6 Persistencia, presets, idiomas y respaldos

- `save_master_data` escribe a un temporal en `data/` y hace `os.replace` (**atómico**) (`services/storage.py:772-776`); antes guarda un backup del estado previo si cambió (763-770).
- Máximo 25 respaldos, podados por `mtime` (22, 678-684).
- `restore_backup` valida con `basename` + extensión `.json` y guarda un backup `pre_restore` (700-708).
- `load_master_data` siembra desde `Plantilla_CV_Jose_Aravena.xlsx` si existe (717-721) y si no crea un starter vacío (724-758). No hay migración por `version`.
- Presets: 3 base (`preset-integral`, `preset-manufactura`, `preset-dev-cad`, `storage.py:328-385`); el usuario puede crear/eliminar presets desde la UI.
- Idiomas: ES base + `translations.en`; el editor distingue "capa de traducción" y mantiene el español intacto.

---

## 3. Fortalezas reales (con evidencia)

1. **Escritura atómica del JSON** con temporal + `os.replace` y limpieza del temporal si falla: `services/storage.py:772-780`. Evita JSON a medias por crash.
2. **Backup previo a cada cambio persistido** y poda acotada: `services/storage.py:22, 669-684, 761-770`. El *mecanismo* es correcto (el problema es la cadencia, ver P1-02).
3. **Defensa contra path traversal** en las tres superficies sensibles: foto (`os.path.basename`, `services/image_processor.py:91`), restauración de backup (`basename` + sufijo `.json`, `services/storage.py:701-703`) y nombre de foto en la API (`app.py:128`).
4. **Payload de impresión escapado**: `_safe_json_for_script` sustituye `</` por `<\/` (`app.py:71-72`) y se inyecta con `| safe` en un `<script type="application/json">` (`templates/print_sheet.html:21`). El vector clásico `</script>` queda cerrado.
5. **Datos del CV escapados en el renderer**: `esc()` centralizado en `static/js/cv_renderer.js:141-148`, usado en nombres, bullet, links, tags, QR y cabeceras. Los enlaces se normalizan con `safeUrl` (150-155) y `telHref` (157-160), que neutralizan `javascript:`.
6. **QR en Python puro, sin dependencias**, con versiones/especificaciones ECC M y máscaras con penalización (`services/qr_svg.py:51-62, 137-153, 255-352, 355-384`), y **test que decodifica el QR con OpenCV** para URLs cortas y largas (`tests/test_suite.py:36-59`). Es una decisión de ingeniería excelente para una app offline.
7. **Export headless aislado y acotado**: perfil temporal propio, `--no-first-run`, `--disable-extensions`, sin cabecera/pie de Chromium, timeout 35 s, limpieza en `finally` (`services/pdf_exporter.py:76-98`); error accionable si el PDF está abierto (`131-142`).
8. **PDF enriquecido**: metadatos limpios (`author`, `subject`, `keywords` con skills) y telemetría (`links`, `fonts`, `textChars`, tamaño de página) reutilizable para validaciones (`services/pdf_exporter.py:101-193`).
9. **Export en paralelo**: los dos PDFs se generan concurrentemente (`235-242`), lo que se percibe como "1 clic, pocos segundos".
10. **Auto-layout medido, con cascada y fallback multipágina**: 4 niveles (sidebar → migración de zonas → banner → multipágina), estilos de skills adaptativos y aviso de desborde si `pageTarget=1page` no se logra (`static/js/cv_renderer.js` snapshot 10:11: `createMeasureHost` 170-191, `evaluateSidebarAttempt` 605-690, `computeVisualPlan` ~791-1022). La idea de medir el DOM real en el mismo motor que imprime es la decisión correcta para WYSIWYG.
11. **Fuente única de verdad** con sincronización Visual↔ATS: una skill editada alimenta barras del visual y la línea categorizada del ATS (`storage.py` resolución de skills + `renderAts` snapshot 1188-1262). El README lo promete (`README.md:22`) y el código lo cumple.
12. **Importador Excel solo con stdlib** (zip + XML): `services/storage.py:111-167`. Evita sumar `openpyxl` a la app.
13. **Pipeline de foto cuidado**: orientación EXIF, aplanado de transparencias sobre navy, recorte cuadrado con LANCZOS, zoom/offset acotados (`services/image_processor.py:53-59, 62-79, 82-124`).
14. **Tests end-to-end valiosos**: servidor Flask real en hilo + Edge headless; verifican 1 página, tamaño Letter en puntos, ≥3 links (`mailto:`, `tel:`, shorturl), orden de lectura ATS, orden cronológico corregido, multipágina 2–4 sin páginas en blanco y sin títulos perdidos, EN + QR vectorial + endpoint de auditoría (`tests/test_suite.py:152-396`). Es la parte más valiosa de la red de seguridad.
15. **App 100% local y offline**: sin CDN, sin telemetría a Internet, sin dependencias de red salvo el navegador instalado; el propio arranque avisa si no hay Edge/Chrome (`app.py:146`, `static/js/app.js` baseline 1320-1322).
16. **Código legible**: módulos separados por responsabilidad, `from __future__ import annotations`, type hints, docstrings y nombres descriptivos. Facilita las mejoras incrementales que propone el §11.

---

## 4. Hallazgos priorizados

### 4.1 P1 — Corregir antes de cerrar la iteración

| ID | Descripción | Evidencia (archivo:línea) | Impacto | Recomendación concreta |
|---|---|---|---|---|
| **P1-01** | **Sin validación de estructura al persistir/importar/restaurar y sin recuperación al cargar.** Los endpoints solo comprueban que existan las claves `personal` y `sections`; `sections` puede ser un dict, un número o contener ítems mal tipados. `load_master_data` tampoco valida ni cae a un backup. | `app.py:152-162` (validación mínima), `app.py:318-330` (import JSON), `services/storage.py:700-708` (restore sin validar), `services/storage.py:711-715` (`json.load` sin try/fallback), `services/storage.py:784-913` (`resolve_cv` asume listas/dicts) | Un JSON "válido" pero mal tipado (p. ej. `{"personal":{},"sections":{}}`) se guarda, y a partir de ahí **todas** las vistas fallan con 500. Los backups existen en disco, pero la UI no carga para restaurarlos: **app inutilizable hasta editar el archivo a mano**. | Crear `normalize_master(data) -> (master, errors)` en `storage.py`: exigir `sections`/`skills`/`presets` listas, secciones con `items` lista, skills numéricas 0–100, strings en campos de texto; devolver 422 con detalle en `PUT /api/cv`, `/api/import/json` y restore. En `load_master_data`, envolver `json.load` en try y, si falla, cargar el backup válido más reciente y marcar `recovered: true` en `/api/cv` para avisar en UI. Añadir test: payload inválido → 4xx y `GET /api/cv` sigue devolviendo 200. |
| **P1-02** | **El historial de respaldos se consume a velocidad de tecleo.** `commitChange` llama a `scheduleSave(false)` en cada pulsación (debounce 350 ms); cada guardado distinto crea un snapshot completo (`MAX_BACKUPS = 25`). En la práctica, 25 respaldos equivalen a unos segundos de escritura; no hay snapshots por sesión ni antes de operaciones destructivas (salvo import/restore). | `static/js/app.js` baseline 09:28: `scheduleSave` 206-210, `commitChange` 229-236, inputs 944-964 (snapshot 10:14: 360-393); `services/storage.py:22` (`MAX_BACKUPS=25`), `669-684` (creación/poda), `761-770` (backup en cada save); UI promete "últimos 25 cambios": `templates/index.html:530`; README `README.md:25` | La funcionalidad estrella de recuperación no protege de errores reales (borrar una sección y luego teclear 10 s la elimina del historial). Restaurar puede devolver un estado intermedio de una palabra. | Separar **autosave** de **backup semántico**: snapshot al iniciar sesión de edición, throttle a 1 cada 60 s, snapshot forzado antes de acciones destructivas (borrar sección/ítem, importar, restaurar, cambiar preset que altere estructura) y rotación por antigüedad (p. ej. 10 recientes + 20 horarios) o compresión. Etiquetar el origen (`label`) y mostrar cadencia real en el modal. Test de cadencia/poda. |
| **P1-03** | **El PDF exportado no se verifica: si el layout mide de menos, el contenido se recorta en silencio.** `.cv-page` tiene alto fijo y `overflow: hidden`; la paginación depende de mediciones DOM del mismo motor, pero no hay comprobación post-export de que el texto del PDF contenga todo lo esperado. Agravante: el nuevo selector de tipografías cambia las métricas del texto, justo el escenario donde una medición/versión de Edge distinta puede desbordar. | `static/css/cv_print.css:264-274` (alto fijo `816×1054`/`794×1121` y `overflow: hidden` en 269); `static/js/cv_renderer.js` snapshot `createMeasureHost` 170-191 y paginación; `services/pdf_exporter.py:211-253` (no valida texto); la única verificación de "sin recortes" está en `tests/test_suite.py:328-341` | Un PDF visual puede salir con contenido faltante sin ningún aviso, y ese PDF es el entregable que se envía al reclutador. Con fuentes nuevas el riesgo aumenta. | Tras exportar, extraer texto con PyMuPDF (ya se hace en `services/ats_analyzer.py:70-94`) y comprobar presencia de todos los `section.title`/`atsTitle`, todos los `item.title` y la **última viñeta** de cada sección; devolver `warnings` en `/api/export` y mostrarlos en el toast. Mismo chequeo para el PDF Visual (texto, aunque no sea su fin). Test parametrizado por fuente (al menos 3) y por paleta clara/oscura. |

### 4.2 P2 — Siguiente iteración

| ID | Descripción | Evidencia | Impacto | Recomendación |
|---|---|---|---|---|
| **P2-01** | **HTML injection / XSS almacenado en el editor.** Varias interpolaciones en `innerHTML` no escapan datos del CV: checks de auditoría ATS (`c.title`, `c.detail`), chips de keywords, nombre de preset y preview de skills. Un JSON importado con `<img src=x onerror=...>` en un título o viñeta se ejecuta en el origen de la app. | `static/js/app.js` baseline 09:28: `renderTopToolbar` 338, banner de preset 403, `renderAtsSkillsBox` 843, `runAtsAudit` 1216-1224 y 1239-1243 (snapshot 10:14 ≈ 2186-2218); `showToast` 39-45/47-53 usa `innerHTML` | El CV contiene datos personales (email, teléfono, foto). Un archivo importado malicioso + un clic en "Auditor ATS" puede exfiltrarlos. Auto-XSS, pero el vector import es plausible. | Regla: **todo dato del CV se interpola con `escHtml()` o `textContent`**; los mensajes de error del servidor también se escapan. Añadir test con un JSON fixture con HTML. Opcional: CSP mínima vía `after_request`. |
| **P2-02** | **Export concurrente sin serialización.** El temporal hermano tiene nombre determinista (`.<stem>.tmp.pdf`); dos exportaciones simultáneas (dos pestañas, doble request o auditoría ATS + export) usan/borran el mismo temporal y escriben los mismos archivos finales. El servidor es `threaded=True`. | `services/pdf_exporter.py:110-116, 127, 131-142`; `211-253` (sin lock); `app.py:378` (`threaded=True`); `app.py:165-203` | `PermissionError` engañoso, PDF intermedio compartido o resultado inconsistente entre las dos solicitudes; además 4 procesos Edge en paralelo. | `threading.Lock` global en `export_both_pdfs` (o en la ruta) para serializar exportaciones, y nombres temporales únicos con `uuid`. La auditoría ATS también debería tomar un lock o un contador de concurrencia. Test de dos exportaciones concurrentes. |
| **P2-03** | **Auto-layout costoso en cada pulsación, sin presupuesto de rendimiento.** Cada `commitChange` re-renderiza la preview de inmediato (sin debounce) y, en modo "Lado a lado", ejecuta el plan completo dos veces (Visual + ATS). El plan Visual mide cada bloque/ítem varias veces por intento: `sideTotalH` vuelve a medir todos los bloques, `mainSingleH` vuelve a medir todos los headers/units, y la cascada puede probar ~6–10 combinaciones (densidad, estilos, migración, banner, compacto). Se crea/destruye un host de medición por intento. | `static/js/app.js` baseline 229-236/241-269 (snapshot 383-425); `static/js/cv_renderer.js` snapshot 605-690 (`642` re-mide, `660-666` re-mide), cascada ~791-1022, ATS 1264-1271; `createMeasureHost` 170-191 | En CV grandes (el propio test de estrés genera 27 skills, 3 páginas) puede notarse lag al teclear; el riesgo crece con las fuentes nuevas (cada cambio de fuente invalida el layout y exige re-medir). | Debounce de preview (120–180 ms o `requestAnimationFrame` con coalescencia); memoizar `measureHtml` por `(html, ancho, fuente, densidad)` con `Map`; crear **un** host de medición por plan y reutilizarlo; medir cada html una sola vez (no re-medir totales); cortar la cascada antes si el resultado ya cumple; medir duración y mostrarla en telemetría. Añadir test de presupuesto (p. ej. resolve+render < 300 ms por fixture). |
| **P2-04** | **`resolve_cv` duplicado en Python y JS, sin test de paridad.** La resolución se reimplementa en `services/storage.py` y en `app.js` (`resolveClientCv`). Ya hay diferencias sutiles: el servidor filtra `None` al mergear `layout` del preset, el cliente copia cualquier clave con `Object.assign`. No existe una prueba que compare ambas resoluciones. | `services/storage.py:784-913`; `static/js/app.js` snapshot 223-327 (baseline 69-170); `services/storage.py:861-862` vs baseline `app.js:130-132` | Divergencia silenciosa preview↔PDF a medida que presets/idiomas/plantillas crezcan: se ve una cosa y se exporta otra. | Mínimo: fixtures JSON de resolución (ES/EN × 3 presets) generados desde Python y un script Node/test que compare con `CVRenderer`/`resolveClientCv`. Alternativa incremental: exponer `GET /api/cv/resolved?preset&lang` y usarlo también en preview (si el costo de latencia es aceptable). |
| **P2-05** | **La suite no es reproducible desde un entorno limpio.** Importa `cv2` y `numpy` y usa `requests`, pero `requirements.txt` solo declara Flask/Jinja2/Pillow/PyMuPDF; README lista solo esas 4. Instalar según README y correr tests falla al importar. | `tests/test_suite.py:11-15` (`import cv2`, `numpy`, `pymupdf`, `pytest`, `werkzeug`), `:153` y `:161` (`import requests`); `requirements.txt:1-4`; `README.md:27-30` | El baseline "7 passed" no se puede reproducir en una máquina nueva; nadie puede confiar en la red de seguridad. | `requirements-dev.txt` con `pytest`, `opencv-python(-headless)`, `numpy`, `requests` (+ versiones); README con "cómo correr tests" y requisito de Edge/Chrome; opcional marker `@pytest.mark.needs_browser` con skip claro. |
| **P2-06** | **Import de JSON con errores no controlados.** `request.files["file"].read()` + `json.loads` sin try: un archivo no UTF-8 o con JSON roto devuelve 500 HTML, y el cliente hace `res.json()` → error opaco ("Unexpected token"). | `app.py:318-330` (322-323), `static/js/app.js` baseline 1290-1308 (snapshot 2260-2278) | Mala UX y diagnóstico confuso; el usuario no sabe qué archivo importó mal. | `try/except (UnicodeDecodeError, json.JSONDecodeError)` → 400 JSON con mensaje claro; validar tamaño y top-level; en el cliente, parsear tolerante y mostrar `data.error || texto`. |
| **P2-07** | **El preset "Manufactura, Chapa Metálica y DFM" no aplica su titular/resumen en ES en los datos actuales, y el test que lo cubre es débil.** Los defaults del importador traen overrides con texto, pero `data/cv_master.json` los tiene en `null`; el test pasa porque verifica "Chapa Metálica", que también está en el titular base. | `data/cv_master.json:58` (`"headline": null`), `:65` (`"summary": null`) vs `services/storage.py:350-356` (defaults con texto); `tests/test_suite.py:82-83` (aserción débil) | El preset sectorial no cambia el mensaje en español, que es justo su promesa; el test da falsa confianza. | Migrar los datos: rellenar overrides de `preset-manufactura` (o derivarlos de `translations.presets`), y test que compare el headline exacto usado por cada preset en ES y EN. Añadir test de que los overrides del JSON coinciden con los defaults esperados. |
| **P2-08** | **`page2Style` no se aplica al render si la sidebar tiene contenido en página 2, y la paginación no depende de esa preferencia.** La opción "Encabezado compacto + Ancho completo" es efectivamente ignorada cuando `sideBlocks.length > 0`; además la altura disponible de página 2 usa una constante para ambos estilos. | `static/js/cv_renderer.js` snapshot 1078 (`useSidebarOnPage = p === 0 || sideBlocks.length > 0 || page2StylePref === "sidebar"`), 654 (constante `dims.h - 46 - 48`); `templates/index.html:278-283` (opciones) | Opción de UI que no hace lo que dice; layout percibido como errático en documentos de 2 páginas. | Implementar la preferencia en render y paginación (si `fullwidth`, no dibujar sidebar en p≥2 y recalcular altura con el header compacto), o corregir la etiqueta/ocultar la opción. Test por cada valor de `page2Style` con contenido multipágina. |
| **P2-09** | **Autosave sin flush de salida ni reintento.** Ventana de 350 ms, guardado "best effort": si falla solo cambia el badge; no hay retry, no hay aviso al cerrar y no hay `beforeunload`/`pagehide`. | `static/js/app.js` baseline 206-236 (snapshot 360-393); no hay `beforeunload`/`visibilitychange` en el archivo (búsqueda negativa) | Cerrar la pestaña o perder la conexión con el servidor puede perder los últimos cambios sin aviso. | Flush en `pagehide`/`visibilitychange` (`fetch(..., {keepalive:true})` o `sendBeacon`); reintento con backoff y marca `dirty`; aviso `beforeunload` si hay cambios sin confirmar. Test manual documentado. |
| **P2-10** | **Superficie web local sin autenticación ni validación de Host/Origin.** La app escucha en `127.0.0.1` (bien), pero no hay comprobación de `Host`/`Origin` ni token de sesión; `--host` permite abrirla a la LAN; las URLs internas del render headless se construyen desde `request.host_url`. Un ataque clásico de *DNS rebinding* contra apps localhost permite leer/escribir el CV (PII) si el navegador resuelve un dominio del atacante a 127.0.0.1. | `app.py:44-46` (sin hooks de seguridad), `152-162` (escritura), `182` y `262` (`request.host_url`), `362-378` (`--host`, default `127.0.0.1`); no hay `before_request` ni `TRUSTED_HOSTS` en `app.py` | Exposición/alteración de datos personales locales (email, teléfono, foto) y del CV; el vector requiere que el usuario visite una página maliciosa mientras la app está abierta. | `before_request` que valide `Host`/`Origin` contra `{127.0.0.1:<port>, localhost:<port>}`; token por sesión inyectado en `index.html` y exigido en cabecera para rutas mutantes; advertir/confirmar si se usa `--host` distinto de loopback; documentar el modelo de amenaza. |
| **P2-11** | **Imágenes sin límites de píxeles ni validación de contenido.** Se acepta hasta 16 MB por request y se lee todo en memoria; una imagen comprimida con millones de píxeles puede agotar CPU/RAM o disparar `DecompressionBombError`; el 400 devuelve `str(exc)` crudo. | `app.py:45` (`MAX_CONTENT_LENGTH`), `app.py:206-225`; `services/image_processor.py:62-79` (decodifica y guarda), `:40-42` (inspección sin try) | DoS local accidental/autoinfligido; mensajes feos; foto corrupta puede tumbar `/api/cv` (ver P3-04). | `Image.MAX_IMAGE_PIXELS` explícito + límite propio (p. ej. 30 MP), validar firma/magic además de extensión, redimensionar al guardar (máx. 1600 px) y devolver errores en español sin traza. |
| **P2-12** | **Riesgo emergente de la IA: configuración dentro del CV.** El JS nuevo guarda preferencias `ui` y `ai` dentro del `master` (`ensureMasterDefaults`), que se autosalva en `cv_master.json` y por tanto viaja en backups/import/export. Un JSON importado puede traer `ai.endpoints` apuntando a un servidor remoto del atacante; si el backend futuro los usa sin validar, "Traducir/Sugerencias" enviaría el CV (PII) fuera del equipo. | `static/js/app.js` snapshot 79-121 (108-120 `m.ui`, `m.ai`), `185-199` (`aiSettings`), endpoints IA invocados en snapshot 1490/1669; `services/storage.py:761-781` (guarda el master completo); `data/cv_master.json` aún sin `ui`/`ai` | Exfiltración de datos personales y SSRF en la feature nueva; además ensucia el JSON del CV y los backups con configuración no-CV. | Separar configuración de la app del CV: `data/ai_config.json` (gitignored) o `localStorage` + validación server-side; **allowlist de endpoints** (solo `http://127.0.0.1:*`/`localhost` por defecto, con confirmación explícita para remotos); nunca persistir API keys en `cv_master.json`/backups; validar el esquema de URL y bloquear `file:`, `javascript:`, credenciales embebidas. Ver §8.5. |
| **P2-13** | **Accesibilidad incompleta en modales y teclado.** Los modales no tienen `role="dialog"`/`aria-modal`, no cierran con ESC ni atrapan el foco; los botones ✕ no tienen `aria-label`; las pestañas tienen `role="tab"` pero no `aria-selected`/`aria-controls`, y los paneles no son `role="tabpanel"`; reordenar secciones/ítems es **solo drag & drop** (sin botones de teclado como los que sí tienen las skills); `Ctrl+Z` se excluye cuando el foco está en un input. | `templates/index.html:84-91` (tabs), `482-509`, `512-534`, `536-564`, `566-588` (modales; ✕ sin `aria-label` en 486, 516, 541, 571); reordenar: `templates/index.html:229` (texto "arrastra") y DnD en `app.js`; atajo: `app.js` baseline 936-941 | Usuarios de teclado/lector de pantalla no pueden cerrar modales, reordenar secciones ni entender el estado; accesibilidad básica incompleta. | Pase incremental: `role="dialog"` + `aria-modal` + focus trap + ESC + `aria-label` en iconos; `aria-selected`/`aria-controls`; botones ↑/↓ por sección/ítem; `Ctrl+Z` funcional también con foco en inputs (o documentar). |
| **P2-14** | **Riesgo de integración por trabajo en paralelo (transitorio en el corte).** El HTML nuevo ya declara controles que el JS/backend aún no soportaban: `#sel-layout-palette` desapareció del template y seguía enlazado en JS; `renderAllEditors` invocaba funciones no definidas; el archivo mostraba un bloque duplicado/unmatched brace; el JS invocaba `/api/ai/*` inexistentes en `app.py`. | snapshot: `templates/index.html:340-434` (controles nuevos), `static/js/app.js` 10:14 líneas 1065-1070 (llama `renderPaletteGallery`/`renderFontPicker`/`renderDesignSummary`/`renderAiPanel`/`updateAiPill`, no definidas en ese snapshot), 2071-2077 (binding a `#sel-layout-palette` inexistente en el template), 1826-1837 (bloque duplicado), 1490/1669 (`/api/ai/...`); `app.py` estable sin rutas IA | Al corte, la UI no arranca correctamente (boot cae en el catch) y los controles nuevos no responden; si se prueba "a mano" ahora se concluye erróneamente que las mejoras no funcionan. | Checklists de integración del §8.7 + helper `on(selector, evento, fn)` con null-guard (los `$("#x").onclick = ...` actuales revientan si el template cambia) + `node --check`/lint en el flujo de trabajo + correr la suite antes de mergear. |

### 4.3 P3 — Pulido y deuda menor

| ID | Descripción | Evidencia | Impacto | Recomendación |
|---|---|---|---|---|
| **P3-01** | Carreras menores de respaldos en servidor multihilo: `list_backups` hace `glob` y luego `stat` (un archivo podado entre medio lanza `FileNotFoundError`); dos guardados concurrentes pueden podar a la vez. | `services/storage.py:678-684, 687-697`; `app.py:378` (`threaded=True`) | Excepción aislada en `/api/cv`/`/api/backups` bajo concurrencia real (dos pestañas). | Capturar `FileNotFoundError` en el listado y usar un lock de respaldos. |
| **P3-02** | Caché temporal de estados: las entradas solo se purgan al insertar una nueva (si no hay más auditorías, quedan en RAM) y el token viaja en la URL del render headless (queda en logs/historial del proceso). | `app.py:48-68`, `261-263` | Retención de PII en memoria y en logs por más tiempo del necesario; riesgo bajo (local). | Purgar al consumir (`pop`) y/o TTL comprobado en lectura; no loggear el token. |
| **P3-03** | QR: lista `rects` muerta y errores de URL silenciosos en la UI (el catch solo hace `console.error`). | `services/qr_svg.py:400-402`; `app.py:236-246`; `static/js/app.js` baseline 1151-1165 (snapshot 2121-2135) | Código muerto; usuario que pega una URL demasiado larga no recibe feedback (el QR simplemente desaparece). | Eliminar `rects`; mostrar toast con el error devuelto por `/api/qr`. |
| **P3-04** | Foto corrupta/ilegible puede tumbar la carga completa: `inspect_photo` y `render_cropped_data_uri` abren el archivo sin try en `GET /api/cv`. | `app.py:127-130, 228-233`; `services/image_processor.py:40-42, 103-104` | Un archivo dañado en `data/assets/` deja la app sin cargar. | try/except + `photoInfo.exists=false` y placeholder; aviso en UI. |
| **P3-05** | Redondeo de página en A4/Letter: `1054 px = 790,5 pt` vs 792 pt de Letter; `1121 px = 840,75 pt` vs 841,89 pt de A4; los tests solo cubren Letter. | `static/css/cv_print.css:264-279`; `static/js/cv_renderer.js` snapshot 8-11; `tests/test_suite.py:179` (solo Letter) | Diferencia sub-punto (no se observó clipping, pero no es verificable sin ejecutar); cobertura incompleta de A4. | Ajustar altos a 1056/1122 px o validar con test A4 (tamaño de página y contenido). |
| **P3-06** | Export atado a `--headless=new` y rutas Windows hardcodeadas; sin opción de configurar navegador ni fallback si una versión no soporta el flag. | `services/pdf_exporter.py:20-25, 78-89` | En equipos con Edge viejo/portable, el export falla con un mensaje que no ofrece salida. | Fallback `--headless` y variables de entorno/CLI para ruta del navegador (`--browser`). |
| **P3-07** | Dependencias sin pin superior ni lockfile; README dice Python 3.12+ aunque el código corre en 3.10+; sin CI. | `requirements.txt:1-4`; `README.md:27-30` | Deriva de versiones (PyMuPDF/Flask) y regresiones no detectadas. | Pins compatibles (`~=`), lockfile opcional (pip-tools), CI con pytest (marcando tests que requieren Edge). |
| **P3-08** | Higiene de repo y privacidad: no hay `.gitignore` ni `LICENSE`; el repo contiene `data/cv_master.json`, `data/assets/foto.jpg`, PDFs y backups con datos personales; PyMuPDF es AGPL (relevante solo si se distribuye). | inventario del proyecto; `README.md`; `data/cv_master.json:16-25` (email/teléfono); `data/assets/foto.jpg` | Publicar el proyecto accidentalmente expone la PII; ambigüedad de licencia. | `.gitignore` con `data/`, `*.pdf`, `data/backups/`, `__pycache__`, `.pytest_cache`; explicitar licencia y la de PyMuPDF si se distribuye. |
| **P3-09** | Código muerto/campos no usados en el renderer (`pinnedPage1`, `isQr`, `mainAvailFirst`, `mainSingleH`, `formatDisplayUrl` trivial). | `static/js/cv_renderer.js` baseline 343-346, 374, 585-586 (snapshot equivalente) | Ruido de mantenimiento. | Limpiar en una pasada sin cambio funcional. |
| **P3-10** | UX: `confirm()`/`prompt()` nativos; Undo de 30 snapshots **sin redo** y por pulsación; el botón "Analizar Coincidencia" re-lanza un render headless completo en vez de reutilizar el último texto extraído; `runAtsAudit` no deshabilita botones (doble clic = dos Edge). | `static/js/app.js` baseline 607/910/927/1272; `undoStack` 175-180; `1125` y `1199-1250`; `runAtsAudit` sin `disabled` | Fricción y operaciones caras inesperadas. | Diálogos propios o al menos `confirm` solo en destructivos; redo (`Ctrl+Shift+Z`) o stack coalescido; cachear el texto de la última auditoría y usarlo para el matcher; deshabilitar mientras corre. |
| **P3-11** | Zoom "Ajustar" posiblemente descentrado: el `transform-origin: top center` se aplica al wrapper cuyo ancho ya se redujo a `pageW * scale`, el hijo mide `pageW`. | `static/js/app.js` baseline 304-329; `static/css/app.css` (snapshot: `.sheet-zoom-wrap`); no verificable sin ejecutar | Hoja visualmente desplazada/desbordada en el panel de preview. | Cambiar a `transform-origin: top left` + hack de ancho, o centrar con `translateX(-50%)`; verificar a 65/80/100% y en "Lado a lado". |
| **P3-12** | Observabilidad y mensajes: no hay log a archivo; varias rutas devuelven `str(exc)` al cliente (puede incluir rutas del sistema); el detalle de errores del navegador headless se trunca a 300 caracteres. | `app.py:200-203, 276-277, 303-304, 358-359`; `services/pdf_exporter.py:91-95` | Diagnóstico difícil para el dueño y fuga leve de rutas locales. | Log rotativo local (`data/logs/`), mensaje genérico al cliente + `errorId`, dejar el detalle en el log. |
| **P3-13** | `jobDescription` sin límite de longitud: se acepta hasta 16 MB y se le pasan regex/frases al matcher. | `app.py:258`; `services/ats_analyzer.py:219-258` | CPU innecesaria con pegados gigantes. | Truncar a ~20.000 caracteres con aviso. |
| **P3-14** | Duplicación de la "fuente de verdad" de plantillas/tipografías: catálogo en JS, clases en CSS, texto "11 plantillas" hardcodeado en el HTML y defaults en Python; si alguien añade una paleta y olvida una capa, la UI muestra algo que el PDF no tiene. | `static/js/cv_renderer.js` snapshot 19-63; `static/css/cv_print.css:48-248`; `templates/index.html:360`; `services/storage.py:655,748` | Desincronización silenciosa al seguir creciendo el catálogo. | Al menos un test que verifique que cada `PALETTES.id` tiene clase `.palette-<id>` (leer CSS en test) y cada `FONTS.id` clase `.font-<id>`; derivar el texto del contador del catálogo. |

---

## 5. Robustez y seguridad

### 5.1 Validación de entrada
La validación actual es **de presencia, no de esquema** (`app.py:155, 327`). Consecuencias: tipos inesperados se persisten; valores numéricos como `zoom`/`offsetX` se convierten con `float()` sin try (`services/image_processor.py:99-101`) y un string no numérico rompería `/api/cv`; `skills[].level` se usa con `Number(...||0)` en el renderer (defensivo) pero el ATS y la resolución no validan. **Recomendación:** una función de normalización pura en `services/storage.py` (sin cambiar de framework ni de esquema de almacenamiento) aplicada en todos los puntos de entrada, con lista de errores por campo y política "reparar lo recuperable, rechazar lo estructural". Añadir `version` real + `migrate_master()` (hoy `"version": 1` existe pero nada lo lee: `data/cv_master.json:667`, `services/storage.py:629-630, 711-758`).

### 5.2 Rutas y archivos
Bien resuelto en lo esencial: `basename` en foto y restauración, `os.replace` atómico, temporales con `tempfile`, limpieza en `finally`, sin escritura fuera de `data/` y de la carpeta del proyecto (`BASE_DIR`). Puntos a vigilar:
- `restore_backup` confía en cualquier `.json` del directorio de backups (sin validación de estructura → P1-01).
- `output_dir` del export es `BASE_DIR`, sin parámetro de UI (correcto para el diseño actual); si el usuario abre un PDF y vuelve a exportar, el 409 está bien tratado.
- La ruta `/print/<variant>` no exige token: si el token falta o expiró, cae al master guardado (`app.py:99`). No es un agujero (solo lee), pero conviene documentarlo.

### 5.3 Dependencias
`requirements.txt` está incompleto para tests (P2-05). Además: PyMuPDF es AGPL (P3-08), `python-docx`/`openpyxl` no se usan (bien), y el importador Excel con stdlib es una fortaleza. El `.bat` asume `python` en PATH y no crea/activa entorno virtual ni instala dependencias (`Iniciar_App_CV.bat:8`): si falta Flask, el usuario ve un traceback y el mensaje genérico de errorlevel.

### 5.4 Manejo de errores
Hay buen tratamiento donde más duele (PDF abierto → 409 con instrucciones; export → 500 con prefijo; auditoría → error legible; import → 400). Faltan: import JSON con archivo roto (P2-06), foto corrupta (P3-04), errores de QR silenciosos (P3-03), respaldos con carreras (P3-01) y **reintento** de autosave (P2-09).

### 5.5 Privacidad de datos locales
El diseño es correcto para una app personal: todo local, sin CDN ni telemetría propia, solo el navegador instalado y (con la feature nueva) un servidor de IA local. Riesgos concretos: PII en `data/cv_master.json`, `foto.jpg`, backups y PDFs sin `.gitignore` (P3-08); tokens de estado en RAM/URL (P3-02); superficie local sin Host/auth (P2-10); y **la feature de IA**, donde la promesa "nada sale a internet" solo será cierta si el backend valida que el endpoint es loopback y no acepta endpoints importados/remotos sin confirmación (P2-12 y §8.5). El navegador headless arranca con perfil temporal, pero no se le pasan flags de red (`--disable-background-networking`, `--no-pings`, `--disable-sync`, etc.); no es verificable por lectura si Edge contacta a Microsoft, y para una app que promete 100% offline conviene añadirlos.

### 5.6 Superficie web local
`127.0.0.1` por defecto es correcto. Falta: validación de `Host`/`Origin`, token de sesión para mutaciones, y advertencia si se usa `--host 0.0.0.0` (una opción pensada para LAN que convierte un editor personal en un endpoint de PII sin autenticación). El JSON de importación no valida profundamente, y una web externa podría intentar formularios simples contra endpoints multipart (`/api/photo`, `/api/import/xlsx`); el daño requiere interacción del usuario, pero el modelo de amenaza debe quedar escrito.

---

## 6. Rendimiento

**6.1 Mediciones DOM por intento de layout (foco del encargo).**
Cada edición dispara `commitChange → refreshLivePreview` sin debounce (`app.js` baseline 229-236; snapshot 383-425). El plan Visual llama a `evaluateSidebarAttempt`/`evaluateBannerAttempt`, y **cada intento** crea un host de medición (offscreen, `getBoundingClientRect` por bloque y por ítem) y lo destruye; dentro de un intento hay mediciones repetidas:
- `paginateSidebarBlocks` mide cada bloque una vez (635-641), y luego `sideTotalH` **vuelve a medir todos** (642).
- `paginateMainChunks` mide headers y units (650-657), y `mainSingleH` **vuelve a medir headers y units** (660-666).
- En el banner, `gridTotalH` y `paginateMainChunks` repiten el patrón.
- La cascada `auto` puede evaluar: sidebar equilibrado, sidebar cómodo (si holgado), migración de sección flexible, estilos de skills alternativos (hasta 2), migrar skills al main, densidad compacta, compacta+migración, banner equilibrado y banner compacto ≈ **hasta 10 planes completos**.
En modo "Lado a lado" esto se duplica (Visual + ATS, `renderAts` también pagina con mediciones, snapshot 1264-1271). Para un CV de 1 página es tolerable; para un CV estresado (27 skills/3 páginas) es el principal candidato a lag al teclear, y las mejoras en curso (cambio de fuente/paleta) multiplican la frecuencia porque cada cambio invalida el layout. **Acciones de bajo riesgo y alto impacto:** debounce de preview; caché `Map` de `measureHtml` por `(html, ancho, fuente, densidad)`; un solo host de medición por plan; evitar re-mediciones de totales; cortar la cascada en el primer plan que cumpla; medir y mostrar ms en telemetría.

**6.2 Export.**
Los dos PDFs se generan en paralelo (bien) pero cada uno arranca un Edge headless con perfil temporal nuevo: el coste dominante es el arranque del motor, no el render. Oportunidad incremental: reutilizar un solo proceso de Edge (DevTools `Page.printToPDF`) o al menos reutilizar el perfil temporal entre ambas llamadas; y serializar exportaciones concurrentes (P2-02) para no lanzar 4 Edge a la vez.

**6.3 Autosave/backups.**
350 ms de debounce y escritura atómica es razonable para el JSON (~23 KB), pero cada guardado distinto **además** escribe un backup completo (25 × 23 KB ≈ 575 KB, aceptable) y poda el directorio en cada snapshot (glob + stat + unlink). El coste es bajo pero el patrón es el problema de datos (P1-02), no el rendimiento.

**6.4 Foto y QR.**
Cada movimiento de slider re-decodifica la foto original y re-encodea un JPEG 600×600 (`image_processor.py:82-124`) con debounce de 120 ms: aceptable en un equipo moderno, pero puede notarse en fotos grandes; cachear el último recorte o bajar a 400 px para preview. El QR se regenera en cada cambio de URL (debounce 180 ms) con búsqueda de máscara sobre la matriz (hasta 8 máscaras × penalización): barato (ms) para versiones ≤10.

**6.5 Auditoría ATS.**
Cada clic en "Auditor ATS" (y el botón "Analizar Coincidencia", que reutiliza el mismo handler) lanza un render headless completo para re-extraer el mismo PDF (`app.py:261-270`). En una sesión de edición se repite muchas veces. Oportunidad: cachear el último texto extraído+checks y hacer el matcher contra él, re-renderizando solo si el master cambió (hash).

---

## 7. UX y accesibilidad

**7.1 Tema claro/oscuro (mejora en curso, ver §8.2).** En el núcleo estable la UI era solo oscura; en el snapshot ya existen tokens `:root[data-theme="dark"|"light"]`, meta `color-scheme`, bootstrap inline antes del primer pintado (evita FOUC) y estilos de componentes nuevos (`app.css` snapshot 10-95, 180-255, 1890+). Falta ver el resultado real y el contraste.

**7.2 Contraste.** La UI oscura tiene buen contraste en textos principales (p. ej. `--ui-muted #94A3B8` sobre `--ui-surface #111827` ≈ 6,9:1; acento `#38BDF8` sobre card ≈ 6,8:1 — cálculo manual WCAG, verificar con herramienta). Los puntos delicados son el **texto pequeño** del CV (`.cv-contact-label` 7,1 pt, `.cv-chips-cat` 7,4 pt, `.cv-qr-caption` 7,4 pt: `cv_print.css:462-470, 584-591, 678-684`) y, en la plantilla clara nueva, `--cv-side-muted: #7A6553` sobre `--cv-navy: #F2E7D8` ≈ **4,5:1** en 7,1 pt (al límite AA): conviene medir todas las paletas y subir el token si no pasa con margen.

**7.3 Atajos y teclado.** Solo existe `Ctrl+Z` global (excluido en inputs) y el nuevo `Ctrl+Shift+T` está anunciado en `templates/index.html:37` — **verificar que esté implementado** (al corte no era verificable). No hay redo, ni atajos para exportar/guardar, ni ESC para modales, ni navegación de pestañas con flechas. El reordenamiento por drag & drop no tiene alternativa de teclado (las skills sí tienen ↑/↓, secciones/ítems no).

**7.4 Modales y feedback.** Los modales de ATS y respaldos funcionan con botón ✕; no cierran con ESC ni con clic fuera, no atrapan foco, y los iconos ✕ no tienen nombre accesible. Los errores de red se muestran como toast, pero varios fallos son silenciosos (`console.error`): QR fallido, preview de foto. Los toasts duran 5,5 s sin pausa ni cierre manual. El autosave comunica estado con un badge ("Guardando…"/"Error al guardar") pero no reintenta ni bloquea el cierre.

**7.5 Undo.** 30 snapshots completos por sesión, uno por pulsación (no coalescido): `Ctrl+Z` fuera de inputs deshace "una tecla", y dentro de un input no hay undo de aplicación. Sin redo. Aceptable para un editor personal, mejorable.

**7.6 Responsive.** Con la barra superior creciendo (IA + Traducir + Sugerencias + tema), el topbar pasó a `min-height: 58px` con `flex-wrap` y se añadieron media queries a 1500/1240/1100/680 px (`app.css` snapshot 180-193, 2157-2207): mejor que el baseline (54 px fijos). Aun así, en 1366×768 conviene probar que los botones nuevos no expulsan la CTA de exportar ni rompen la telemetría; las pestañas nuevas pasan a 6 y el CSS las pone en rejilla de 3 columnas (2 filas) — verificar que sea intencional y legible en 470 px de panel.

---

## 8. Estado actual de las mejoras en curso y riesgos para la implementación

> **Corte:** 2026-11-23 ~10:16. Los frontales (`index.html`, `app.css`, `cv_renderer.js`, `app.js`) estaban siendo reescritos; `app.py` y `services/` seguían estables (09:19–09:25). Esta sección describe **lo que había** y **lo que hay que cuidar cuando aterrice**, no defectos definitivos de producto. El §8.7 es el checklist de aceptación.

### 8.1 Fotografía del árbol de trabajo

| Capa | Estado observado |
|---|---|
| `templates/index.html` (snapshot 10:12) | 6 pestañas (Perfil, Contenido, Habilidades, Auto-Layout, **Apariencia**, **IA Local**); botón de tema; barra IA con "Traducir" y "Sugerencias" junto a "Generar Ambos PDFs"; tarjeta de apariencia con tema (claro/oscuro/sistema), galería de paletas y selector de fuentes; 3 modales nuevos (traducir, sugerencias) con progreso. |
| `static/css/cv_print.css` (snapshot 10:11) | **11 paletas** (`:48-229`) con tokens extendidos (`--cv-side-*`, 25-38) y **13 tipografías** (232-248); el ATS ahora usa `font-family: var(--cv-font)` (1087-1092); plantilla clara `sand_terracotta` con tokens de texto sobre marca (137-160). |
| `static/js/cv_renderer.js` (snapshot 10:11) | Catálogo `PALETTES`/`FONTS` (19-63), `safePalette`/`safeFont` (55-63), `sheetTokens`/`paletteSwatch`/`fontStack` (65-107), **host de medición con clase de fuente** (170-191), render visual con paleta+fuente (1034-1040), ATS con fuente (1152, 1274), API pública del catálogo (1328-1341). |
| `static/css/app.css` (snapshot 10:13) | Tokens de tema oscuro (10-53) y claro (55-95), estilos de tema, AI pill, botones IA, galerías, diagnóstico de layout, progreso/log de traducción, modales nuevos y responsive. |
| `static/js/app.js` (10:14 → 10:16) | **En reescritura activa.** Ya tenía bootstrap de defaults/tema/IA (79-199), `postJson` (55-74), y el código de traducción por lotes contra `/api/ai/*`; al snapshot **no era ejecutable**: `renderAllEditors` llamaba 5 funciones inexistentes (1065-1070), había un bloque duplicado (1826-1837) y bindings a controles retirados (2071). A las 10:16 seguía creciendo (90 KB). |
| `app.py` (09:25, estable al corte) | **Sin rutas `/api/ai/*`** al corte; llegaron a las 10:18 (ver §0.1). `services/storage.py` tampoco tenía aún `fontFamily`/`ui`/`ai` en sus defaults al corte (llegaron a las 10:18). |
| `services/local_ai.py`, `services/storage.py`, `app.py` (10:18–10:19) | **Capa de IA y migración integradas** al cierre del documento: ver adenda §0.1 y checklist §8.7. |
| `data/cv_master.json` (09:50) | Sin `fontFamily`, `ui` ni `ai`; `layout` solo con las claves antiguas. |
| `tests/test_suite.py` (09:30) | Sin cobertura de paletas, fuentes, tema ni IA. |

### 8.2 (a) Paletas/plantillas visuales — estado y riesgos

**Estado:** requisito superado (11 ≥ 5), y con un diseño correcto: la fuente de verdad de los ids está en `cv_renderer.js`, los colores en CSS, el host de medición recibe la clase de paleta (crítico para que medir y exportar coincidan), el ATS se mantiene neutro por diseño y hay una paleta clara real, no solo una variante de color.

**Riesgos a cuidar:**
1. **Controles retirados con binding vivo.** El baseline tenía un `<select id="sel-layout-palette">` (index.html antiguo 280-286). El template nuevo lo reemplazó por la galería, pero `app.js` seguía asignando `$("#sel-layout-palette").onchange` (snapshot 2071-2077) → `TypeError` al bootear. Solución estructural: helper `on(sel, ev, fn)` con null-guard para que ningún cambio de template rompa el arranque.
2. **Contraste de la plantilla clara a tamaños pequeños.** La paleta `sand_terracotta` (`cv_print.css:137-160`) usa `--cv-side-muted #7A6553` sobre `#F2E7D8` ≈ 4,5:1 en textos de 7,1 pt (`.cv-contact-label`, 462-470): pasa justo. Medir las 11 paletas con una herramienta y fijar un mínimo (p. ej. 4,5:1 para texto normal, 3:1 para ≥18,66 px bold) y aplicarlo también a los "meta" (porcentajes, fechas).
3. **Colores fuera de token.** Quedan valores hardcodeados en reglas del CV visual (p. ej. separador `rgba(148,163,184,.16)` en `cv_print.css:561`, pensado para fondo oscuro; en la plantilla clara casi desaparece; `#FFFFFF` del plato QR en 665 es intencional porque el QR necesita fondo blanco). Revisar con la paleta clara activa.
4. **Cobertura de export.** Añadir test que exporte con al menos: paleta oscura, clara y monocroma, y verifique páginas y texto completo (aprovecha el chequeo de P1-03).
5. **Persistencia/validación.** `safePalette` ya evita ids inválidos; añadir la paleta a los defaults de `storage.py` (ya existe `"palette": "steel_cyan"` en 655/748) y validar el valor en el futuro normalizador.

### 8.3 (b) Renovación de UI con modo claro y oscuro — estado y riesgos

**Estado:** existe ya una base seria: tokens completos para oscuro/claro, `color-scheme`, bootstrap inline para evitar destello (`index.html:9-23`), selector Claro/Oscuro/Sistema, persistencia en `localStorage` y en `master.ui.theme`, y estilos nuevos con tokens (casi todo `app.css` usa `var(--ui-*)`).

**Riesgos a cuidar:**
1. **Doble fuente de verdad del tema.** `index.html:11-22` resuelve y aplica el tema antes del paint con su propia lógica, y `app.js` tiene otra copia (`resolvedTheme`, `applyTheme`, snapshot 123-183). Si se cambia una, la otra puede desincronizar (p. ej. bootstrap lee `cvstudio.uiTheme` pero `master.ui.theme` puede diferir al importar un master). Decidir una precedencia (localStorage como preferencia de UI; master solo si no hay preferencia) y documentarla; idealmente, generar el bootstrap desde el mismo código (un `theme.js` mínimo compartido) o mantener la duplicación con un test.
2. **Tema dentro del JSON del CV.** `master.ui.theme` viaja en backups/import/export y "contamina" el documento portátil. Recomendado: tema **solo** en `localStorage` (preferencia de máquina) y no en el master; si se quiere portabilidad, guardarlo en un objeto `ui` separado y documentar que no es datos del CV.
3. **Contraste y estados en claro.** Verificar: badge de guardado, píldora de IA (`ok/warn/err`), chips hit/miss de keywords, toasts, focus visible (ya hay `outline: 2px solid var(--ui-accent)` en `app.css:149-150`), scrollbar, y el fondo del escenario de preview (`--ui-stage-bg`) detrás de hojas blancas.
4. **Los PDFs no deben verse afectados.** Los tokens del CV están scopeados en `.cv-sheet-root` y la hoja de impresión no carga `app.css` ni `data-theme`; mantener esa separación (no introducir `--ui-*` dentro de `cv_print.css` ni `--cv-*` en los overrides de tema).
5. **QA visual en ambos temas** a 1366×768 y 1920×1080, con preview "Ajustar"/"100%" y modo "Lado a lado".

### 8.4 (c) Selector de 8+ tipografías para ambos CV — estado y riesgos

**Estado:** requisito superado (13 fuentes nativas de Windows), y con dos decisiones acertadas: el **host de medición incluye la clase `font-*`** (`cv_renderer.js:170-191`), que es la trampa clásica (medir con una fuente y exportar con otra), y el **ATS pasó a `var(--cv-font)`** (`cv_print.css:1087-1092`), por lo que la fuente aplica a ambos PDFs, como pide el requisito. `safeFont` protege ids.

**Riesgos a cuidar:**
1. **Persistencia en defaults.** `layout.fontFamily` no existe aún en `storage.py` (starter 740-751 y 647-658 del importador) ni en `data/cv_master.json`. El renderer cae a `"segoe"` (`DEFAULT_FONT`, 20), así que todo funciona, pero conviene declararlo en ambos defaults para que el JSON sea explícito y los tests puedan fijarlo.
2. **Métricas y paginación.** Cambiar de fuente cambia la altura de todo el CV. Verificar con las 13 fuentes (o al menos 4 representativas: `segoe`, `arial`, `bahnschrift`, `georgia`) que la cascada sigue dejando 1–2 páginas sin recortes y que el ATS no cambia de número de páginas de forma inesperada. Test parametrizado + chequeo post-export (§P1-03).
3. **Disponibilidad real de fuentes.** Son nativas de Windows, pero algunas (`Bahnschrift`, `Franklin Gothic Medium`, `Palatino Linotype`, `Candara`) no están en todas las ediciones/idiomas de Windows ni en otros SO. La cadena de fallback debe estar definida (ya lo está en CSS) y, si la fuente elegida no está instalada, el usuario debe verlo en la galería (p. ej. detectar con `document.fonts.check`) para no elegir una fuente que se renderiza como otra. Nota: esto no afecta la consistencia medición↔export en la misma máquina, porque ambos usan el mismo motor y las mismas fuentes.
4. **ATS y legibilidad.** Una serif o una condensada siguen siendo legibles por parsers (el ATS extrae texto), pero el mensaje de la UI debería advertir que las tipografías "técnicas" (`Bahnschrift`, `Franklin`) son más de impacto que de compatibilidad visual.
5. **Catálogo triplicado** (JS/CSS/HTML): test de cardinalidad/cobertura (P3-14).

### 8.5 (d) IA local (Ollama / OpenAI-compatible) — estado y riesgos

**Estado:** la UI está diseñada (pestaña "IA Local" con proveedor/modelo/endpoint/timeout/temperatura, probar conexión, guardar ajustes, estado de traducción pendiente, guía de Ollama/LM Studio; modales de Traducir y Sugerencias con progreso por lotes y log), el renderer no cambia, y `app.js` en reescritura ya invoca `/api/ai/*`. En el corte inicial (10:16) **`app.py` no exponía ninguna ruta de IA**; **ver adenda §0.1**: a las 10:18–10:19 aterrizaron `services/local_ai.py` y las rutas `POST /api/ai/status|test|translate/plan|translate/chunk|suggest`, por lo que los riesgos siguientes ya aplican al código real y no a un hueco pendiente.

**Contrato implícito que el backend debe cumplir** (deducido de la UI/JS en construcción):
- `GET /api/ai/status` y `GET /api/ai/models` (detección de proveedor/modelos, tolerante a servidor apagado).
- `POST /api/ai/translate/plan` (detectar textos ES modificados desde la última traducción, usando hashes en `translations.en._meta.sources`; la UI ya aplica resultados con `applyTranslationResults` y escribe **solo** la capa EN).
- `POST /api/ai/translate/chunk` (traducción por lotes, con progreso/cancelación; devuelve `{translations:{id:texto}}`).
- `POST /api/ai/suggest` (sugerencias estructuradas: score, issues, strengths, quick wins, keyword gaps, headline/summary propuestos, tip ATS; la UI ya escapa el contenido y exige confirmación antes de aplicar — ver `renderSuggestions`/`applySuggestionField` en el snapshot).

**Riesgos y requisitos para cuidar:**
1. **Seguridad de endpoint (SSRF / exfiltración).** El endpoint no puede venir libremente del cliente/JSON importado. Validar en servidor: esquema `http`/`https`, host en allowlist (`127.0.0.1`, `localhost`, y opcionalmente LAN explícita), bloquear IPs privadas si se permite remoto, sin credenciales embebidas, sin `file:`/`javascript:`, y confirmación explícita en UI la primera vez que se apunta a un host no-loopback. Aplicar timeouts al cliente HTTP y límite de respuesta; nunca seguir redirecciones a otros hosts.
2. **Privacidad.** Promesa "nada sale a internet" (`index.html:386`): solo cierta si el endpoint es loopback. Mostrar el host real en la pestaña antes de enviar, enviar el mínimo indispensable (nunca la foto/data-URI ni más campos de los necesarios), no loggear prompts ni respuestas completas, y no mandar el CV a un endpoint remoto sin una advertencia explícita y persistente.
3. **Configuración fuera del CV.** Ver P2-12: mover `ai`/`ui` a `data/ai_config.json` (o `localStorage`) y excluirlo de backups; prohibido guardar API keys en `cv_master.json`.
4. **Parseo robusto de la respuesta del modelo.** Los modelos devuelven JSON con markdown fences, texto extra o JSON roto; el backend debe extraer el primer objeto JSON válido, validar tipos y devolver `raw` para mostrarlo (la UI ya tiene fallback "No se pudo interpretar…"). Nunca ejecutar/evalular la respuesta.
5. **Traducción por lotes determinista.** Mantener el contrato de escribir solo `translations.en` y **nunca** el texto base ES; preservar arrays de `bullets` (la UI ya convierte string→lista, pero el backend debe devolver el tipo correcto); no traducir URLs; marcar hashes solo de lo aplicado; reintentos idempotentes; cancelación (la UI tiene `state.translating`; falta abortar el fetch o el servidor).
6. **Sugerencias no destructivas.** Aplicar solo con confirmación del usuario (ya diseñado); incluir snapshot de undo (ya previsto con `pushUndoSnapshot`); no tocar automáticamente el CV ni la capa EN con las sugerencias.
7. **Concurrencia y bloqueo del export.** No permitir lanzar "Traducir"/"Sugerencias" mientras se exporta (y viceversa) si comparten recursos pesados; deshabilitar botones (la UI ya lo hace para sugerencias; replicar en export/traducción).
8. **Dependencias y tests.** Usar `urllib`/`http.client` de stdlib o declarar `requests` en `requirements.txt`; tests con un servidor HTTP falso local (sin Ollama real) cubriendo: servidor apagado, timeout, JSON inválido, modelo inexistente, 429/500; y tests de que el endpoint no-loopback es rechazado. No añadir IA al flujo de export ni a los tests de export.
9. **Arranque.** La detección de IA no debe bloquear el boot: la UI ya tiene `fetchAiStatus(false)` y píldora de estado; tolerar ausencia del servidor y mantener la app usable sin IA.
10. **Modelo por defecto y guía.** La UI menciona `qwen3-vl:4b-instruct` (index.html:428); conviene un modelo de texto pequeño y rápido para traducción (un modelo VL no es necesario salvo que se use captura de imagen) y documentar en README la instalación de Ollama y el comando `ollama pull`.

### 8.6 Riesgos transversales de la integración (contrato entre capas)

| Riesgo | Evidencia / síntoma | Prevención |
|---|---|---|
| IDs de UI sin binding / bindings a IDs retirados | `#sel-layout-palette` removido y aún enlazado; botones nuevos sin `onclick` en el snapshot | Helper `on()` con null-guard; recorrido de todos los `$("#...")` contra el template (test simple con regex o script de build) |
| Funciones referenciadas y no definidas / duplicación | `renderAllEditors` con 5 llamadas sin definir; bloque duplicado y brace extra al corte | `node --check static/js/app.js`, lint (eslint) en el flujo de trabajo; merge atómico por capa |
| Endpoints invocados y no implementados | `/api/ai/*` en el JS, inexistentes en `app.py` | Tabla de rutas §2.2 actualizada + test de humo que haga `GET /api/ai/status` (o `OPTIONS`) y espere 404/200 coherente; implementar antes de mostrar la UI |
| Esquema del master ampliado (`fontFamily`, `ui`, `ai`, `en._meta`) sin defaults ni migración | `data/cv_master.json` y `storage.py` no los declaran; `version: 1` sin migrador | Añadir defaults a `storage.py` (starter 724-758 e importador 647-658), bump de `version` y `migrate_master()`; normalizador (P1-01) que acepte y complete las claves nuevas |
| Datos de UI/IA dentro del CV | `ensureMasterDefaults` muta el master y el autosave lo persiste | Configuración separada (P2-12) o decisión explícita documentada |
| Cobertura de tests: el baseline no cubre lo nuevo | `tests/test_suite.py` sin cambios | Tests nuevos: catálogo/cardinalidad, export por fuente/paleta, tema (no rompe export), IA con mock, normalización |
| README/documentación desactualizados | `README.md` no menciona paletas/fuentes/tema/IA; no hay sección de tests | Actualizar README + `docs/` (este documento) + requisitos dev |
| Rendimiento agravado por re-layout al cambiar fuente/paleta | ver §6.1 | Debounce + memoización antes de sumar más variantes |

### 8.7 Checklist de aceptación de la iteración (cuando aterrice el trabajo paralelo)

1. `pytest -q` → **7/7** del baseline + tests nuevos verdes (sin requerir Ollama; con Edge/Chrome y `cv2` instalados).
2. `node --check static/js/app.js` y `node --check static/js/cv_renderer.js` (sintaxis).
3. Arranque limpio (sin errores en consola): todos los controles visibles responden; pestañas, tema, galería, fuentes, IA y "Respaldos" sin `TypeError`.
4. Exportar con: ES/EN × 3 presets × `letter` (y al menos un A4) × fuente por defecto y una serif × paleta oscura y clara; verificar 1–2 páginas, links, texto completo y metadatos.
5. Tema: cambiar Claro/Oscuro/Sistema y recargar → sin FOUC y con preferencia estable; PDFs idénticos entre temas de UI.
6. Fuentes: las 13 aparecen en la galería y aplican a **ambos** PDFs; test de al menos 4 fuentes sin recortes (P1-03).
7. Paletas: las 11 aparecen, aplican al preview y al Visual, y el ATS permanece neutro; contraste medido de la paleta clara ≥4,5:1 en textos pequeños.
8. IA: con Ollama apagado, la app sigue usable y muestra estado "no disponible" sin bloqueos; con un servidor falso local, probar conexión/listar modelos/traducir un lote/sugerencias; verificar que **solo** se escribe `translations.en`, que el endpoint no-loopback se rechaza y que no se persisten secretos.
9. Importar un JSON antiguo (sin `fontFamily`/`ui`/`ai`) → la app lo completa sin errores y no pierde datos; importar un JSON inválido → 4xx legible y app intacta.
10. Autosave: cerrar la pestaña inmediatamente después de tipear y reabrir → último cambio presente (P2-09); backup semántico visible (P1-02).
11. `/api/cv` con un master corrupto simulado → recuperación/banner, no 500 (P1-01).
12. `README.md`, `requirements*.txt`, `.gitignore` y `docs/` actualizados; no se commitean `data/`, fotos ni PDFs.

---

## 9. Mantenibilidad

1. **Duplicación `resolve_cv` Python/JS (P2-04).** Es la deuda conceptual más importante: mientras exista, cada regla nueva (plantillas, `fontFamily`, IA) hay que implementarla dos veces y probarla dos veces. Mitigación incremental sin reescribir: fixtures de paridad + test; a medio plazo, endpoint de resolución única.
2. **Duplicación de defaults.** Los presets EN/ES viven a la vez en `services/storage.py:191-385` y en `data/cv_master.json`; ya divergieron (P2-07: manufactura con `null` en JSON y texto en defaults). El JSON manda en runtime; los defaults solo siembran. Recomendación: una sola fuente para el seed (llamar a `_default_presets()` también al construir el starter, ya se hace) y test que compare el JSON real con el seed esperado para detectar deriva.
3. **Tokens y colores.** `cv_print.css` está bien tokenizado en el snapshot (fortaleza), pero cualquier color hardcodeado nuevo rompe el modo claro/plantilla clara. Regla: en el CV visual solo `var(--cv-*)`; en el ATS neutro está permitido el hex fijo intencional (documentarlo).
4. **Catálogos triplicados (P3-14).** JS (ids/textos), CSS (clases/tokens), HTML (texto "11 plantillas"). Es aceptable como diseño (CSS no puede generarse desde JS sin build), pero necesita un test de consistencia.
5. **Versión de esquema.** `version: 1` sin migrador (P1-01). Añadir `migrate_master()` antes de validar, y bump al añadir `fontFamily`/`ui`/`ai`.
6. **Tipado y estilo.** Python tiene type hints y `from __future__ import annotations`; no hay mypy/ruff/black configurados. Añadir `ruff` (check+format) y `mypy` opcional es barato y compatible.
7. **Código muerto** (P3-09) y `formatDisplayUrl` trivial; limpieza en una pasada.
8. **`.bat` de arranque.** Sin venv, sin comprobación de dependencias, sin mensaje de qué instalar (`Iniciar_App_CV.bat:8-12`). Mejora incremental: comprobar `python -c "import flask, PIL, pymupdf"`, ofrecer pip install si falta y pausar con mensaje claro.
9. **Documentación.** README desactualizado respecto de las features nuevas; no hay `docs/` (esta auditoría lo crea); no hay descripción de arquitectura ni del modelo de amenaza. Es justo lo que este documento aporta como base.
10. **Sin `.git`.** No hay historial ni posibilidad de diff/revertir; con trabajo en paralelo es un riesgo operativo (no se puede revisar el diff final). Recomendación fuerte: inicializar git con `.gitignore` antes de la siguiente iteración.

---

## 10. Pruebas: qué cubren y qué falta

### 10.1 Cobertura actual (baseline declarado: 7 passed; no re-ejecutado)

| Test (línea) | Tipo | Qué valida | Valor |
|---|---|---|---|
| `test_qr_svg_decodes_short_and_long_urls` (36) | unitario | QR real decodificado con OpenCV para 3 URLs + SVG generado | Alto (prueba el algoritmo de verdad) |
| `test_storage_presets_translations_and_backup_restore` (62) | unitario | Backup+restore, resolución de presets ES y EN, visibilidad de skills | Medio (aserción del preset débil, P2-07) |
| `test_image_processor_crops_and_disables` (95) | unitario | Recorte/zoom genera data-URI distinta y respeta `enabled` | Medio |
| `test_ats_job_description_matcher` (111) | unitario | Cobertura de keywords/MISS en un caso representativo | Medio |
| `test_routes_smoke_and_baseline_dual_export` (152) | integración | Rutas estáticas 200, export 2 PDFs, 1 página Letter, ≥3 links (`mailto:`, `tel:`, shorturl), orden de lectura ATS y orden cronológico | Muy alto |
| `test_stress_heavy_content_auto_layout_no_clipping` (199) | estrés | CV ampliado (3 experiencias + 2 proyectos + certs + 10 skills): multipágina 2–4, sin páginas casi vacías y sin títulos perdidos (clipping) | Muy alto |
| `test_bilingual_en_qr_banner_and_ats_audit` (344) | integración | Export EN con banner+segments, links del QR, dibujos vectoriales y endpoint `/api/ats-audit` con job match | Alto |

Fortalezas: corren la app real en un hilo y el export real con Edge; verifican lo que más se rompe (paginación, links, orden de lectura). Debilidades: requieren Edge/Chrome + `cv2`/`numpy`/`requests` (P2-05), son lentas (varios exports), dependen de rutas/fixtures reales y **no cubren nada de las mejoras nuevas**.

### 10.2 Faltantes prioritarios

1. **Validación/recuperación (P1-01):** PUT/import/restore con payloads mal tipados, JSON roto, archivo no UTF-8; `GET /api/cv` sigue 200 tras un intento inválido.
2. **Cadencia y poda de backups (P1-02):** N guardados seguidos → verificar número de archivos, antigüedad y que existe backup previo a borrar sección/importar.
3. **Integridad post-export (P1-03):** helper que extrae texto y compara títulos/última viñeta, parametrizado por fuente/paleta/idioma/paper.
4. **Paridad de resolución (P2-04):** fixtures de `resolve_cv` vs `resolveClientCv` (ES/EN × presets × overrides).
5. **XSS (P2-01):** importar JSON con `<img onerror>` y verificar que `audit-checks`/preview no ejecutan.
6. **Concurrencia de export (P2-02):** dos requests simultáneos → ambos 200 y PDFs válidos.
7. **API negativa:** `/api/qr` URL larga; `/api/backups/../x/restore`; `/api/photo` con archivo no imagen; `jobDescription` gigante.
8. **A4 (P3-05):** tamaño de página y contenido.
9. **Nuevas features:** galerías 11 paletas/13 fuentes (cardinalidad y clases CSS), tema no altera PDFs, IA con servidor falso (apagado/timeout/JSON inválido/modelo inexistente/endpoint no permitido).
10. **JS:** no hay runner ni tests de `cv_renderer.js`/`app.js`; mínimo `node --check` en CI y, si se quiere más, tests de funciones puras (`groupSkillsByCategory`, `safePalette/safeFont`, `resolveClientCv` si se exporta para test).

### 10.3 Cómo ejecutar (sugerencia, no ejecutado por esta auditoría)

```bat
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q
```

Requisitos: Windows con Microsoft Edge o Chrome instalado (los tests de integración abren el navegador headless), servidor Flask local en un puerto efímero, sin necesidad de Ollama ni claves. Estimar ~30–90 s. Separar con markers los tests que requieren navegador del resto (unitarios rápidos) y correr los unitarios en CI.

---

## 11. Roadmap priorizado (incremental, sin reescrituras)

El orden respeta dependencias: primero cerrar la iteración en curso y blindar datos; después endurecer; después rendimiento/UX; por último distribución.

| Fase | Objetivo | Ítems | Esfuerzo |
|---|---|---|---|
| **F0. Cierre de iteración** | Dejar el árbol ejecutable y con red de seguridad | Checklist §8.7; P2-14 (null-guards/sintaxis/endpoints IA); P2-05 (requirements dev); P2-06 (errores import); P2-07 (datos preset); P3-14 (test catálogos); README/docs | S–M |
| **F1. Integridad de datos** | Que un JSON malo no pueda inutilizar la app y que los backups sirvan | P1-01 (normalizador + recuperación + versión/migración); P1-02 (backups semánticos + rotación); P2-09 (flush/reintento); test de cadencia y de recuperación | M |
| **F2. Integridad de entregables** | Que el PDF exportado nunca mienta | P1-03 (verificación post-export textos/links + warnings UI); P3-05 (A4); tests por fuente/paleta/idioma | M |
| **F3. Hardening local** | Reducir superficie y mejorar robustez | P2-01 (escapado total/XSS); P2-02 (lock export); P2-10 (Host/Origin/token); P2-11 (imágenes); P3-01/02/04/12 (carreras, caché, foto, logs); flags de red al headless | M |
| **F4. Rendimiento del editor** | Que teclear siga siendo fluido con CV grandes y nuevos controles | P2-03 (debounce + memoización de mediciones + un host + cortar cascada); P3-10 (cachear auditoría); medir ms en telemetría; test de presupuesto | M |
| **F5. UX/accesibilidad y pulido** | Calidad percibida y teclado | P2-13 (modales/ARIA/foco/ESC/reordenar con teclado); contraste de las 11 paletas/2 temas; P3-11 (zoom); undo/redo; `Ctrl+Shift+T` verificado; responsive 1366/1024 | M |
| **F6. IA local lista para uso** | Feature completa, privada y testeada | Backend `/api/ai/*`; allowlist de endpoints; config fuera del CV (P2-12); parseo/chunking/cancelación; tests con mock; README de Ollama; advertencia de privacidad si el endpoint no es loopback | L |
| **F7. Distribución (opcional)** | Que otra persona pueda usarlo | `.gitignore`/licencia; venv + `.bat` con verificación; pins/CI; doc de instalación; limpiar PII de ejemplo | S–M |

**Explícitamente fuera de alcance / no recomendado ahora:** reescritura del renderer, cambio de framework, migrar a base de datos, empaquetar Electron, reemplazar Flask por FastAPI. El diseño actual (JSON + DOM measurement + headless Edge) sostiene bien las mejoras pedidas; lo que falta es contrato, validación y verificación, no arquitectura nueva.

### 11.1 Riesgos específicos por mejora, en una línea

- **(a) Paletas:** binding muerto de `#sel-layout-palette`, contraste en la plantilla clara a 7 pt, colores residuales fuera de token y falta de test de export por paleta.
- **(b) Tema:** doble fuente de verdad (bootstrap vs `app.js`), preferencia de UI dentro del JSON del CV, contraste de estados/badges en claro y QA de ambos temas; los tokens del CV están bien aislados.
- **(c) Fuentes:** declarar `fontFamily` en defaults; **medir siempre con la fuente** (ya resuelto en `createMeasureHost`), ATS con `var(--cv-font)` (ya resuelto), test por fuente y aviso de fuentes no instaladas.
- **(d) IA:** implementar backend antes de mostrar la UI; allowlist de endpoint y confirmación para no-loopback; config fuera del CV; parseo estricto de respuestas; solo capa EN; tests con mock; privacidad explícita.

---

## 12. Anexos

### A. Lo que no se pudo verificar (honestidad de alcance)

- No se ejecutó la app ni `pytest`; el "7 passed" es baseline provisto, no re-verificado. Tiempos, fluidez real, comportamiento del zoom y del tema son inferencias de código.
- No se pudo verificar visualmente el contraste ni el render de las 11 paletas/13 fuentes (requiere ejecutar Edge y medir).
- No se probó Ollama/LM Studio (no forma parte del baseline y el backend no existía al corte).
- No se puede afirmar si Edge headless contacta servicios de Microsoft; se recomiendan flags de red preventivos.
- Los archivos `templates/index.html`, `static/css/app.css`, `static/css/cv_print.css`, `static/js/cv_renderer.js` y `static/js/app.js` estaban en edición: sus citas son **fotografías** del corte y pueden haberse desplazado.
- No hay repositorio git, por lo que no hubo diff ni comparación histórica exacta; la distinción estable/en vuelo se hizo por mtime/tamaño y lectura.

### B. Comandos de verificación sugeridos (no ejecutados)

```bat
REM Sintaxis JS
node --check static\js\app.js
node --check static\js\cv_renderer.js

REM Suite (requiere Edge/Chrome + cv2/numpy/requests)
python -m pytest -q

REM Arranque local sin abrir navegador
python app.py --no-browser
```

### C. Evidencia clave citada (mapa rápido)

- Backend y seguridad: `app.py:44-72` (config/caché/escapado), `152-162` (validación PUT), `165-203` (export/errores), `249-279` (auditoría), `318-337` (import JSON), `362-378` (host/threaded).
- Persistencia: `services/storage.py:22` (tope backups), `669-708` (backups/restore), `711-758` (load), `761-781` (save atómico), `784-913` (resolve).
- Export: `services/pdf_exporter.py:20-36` (navegador), `67-98` (headless), `101-178` (post-proceso/telemetría), `211-253` (dual export).
- ATS: `services/ats_analyzer.py:70-94` (extracción), `97-216` (checks), `219-309` (matcher).
- Foto/QR: `services/image_processor.py:62-124`; `services/qr_svg.py:355-422`.
- Render y auto-layout: `static/js/cv_renderer.js` snapshot `8-63` (dimensiones/catálogos), `170-191` (host de medición), `605-690` (sidebar), `1028-1141` (visual), `1146-1318` (ATS); estilos `static/css/cv_print.css:264-279` (página fija), `1087-1092` (ATS font var).
- Datos y defaults: `data/cv_master.json:12` (paleta), `58/65` (preset manufactura con null), `667` (version); `services/storage.py:328-385` (presets seed), `629-666` (master del importador).
- Tests: `tests/test_suite.py:36-59`, `62-92`, `111-124`, `152-196`, `199-341`, `344-396`.
- Requisitos/documentación: `requirements.txt:1-4`; `README.md:3-30`; `Iniciar_App_CV.bat:8-12`.

---

*Fin de la auditoría. Documento generado en modo lectura; no se modificó ningún otro archivo del proyecto.*

---

## 13. Cierre de la iteración: correcciones aplicadas y verificación

> **Corte:** 2026-11-23, 10:20–10:52 (America/Santiago). Esta sección actualiza los hallazgos del documento con lo que se corrigió **después** del corte original, y registra las verificaciones realmente ejecutadas (suite de tests, matriz de exportaciones, capturas y flujo de IA con Ollama real).

### 13.1 Resultado de la iteración

- **Estado:** los 4 requisitos del encargo están implementados y verificados: **11 plantillas de paleta** (8 nuevas), **tema claro/oscuro/sistema**, **13 tipografías dominantes en ambos CV**, e **IA local** con selector de proveedor/modelo, botones **Traducir** y **Sugerencias** junto a «Generar Ambos PDFs».
- **Suite:** **20 tests pasan** (`python -m pytest tests/test_suite.py -q`, 24,2 s) — 7 del baseline + 13 nuevos.
- **Verificación sintáctica JS:** `node --check` OK en `app.js` y `cv_renderer.js`.
- **Matriz de exportación real (Edge headless):** 11 paletas × 1 página con verificación de contenido OK y **sin warnings**; 13 fuentes con la fuente correctamente **embebida** en el PDF; export EN completo (1 página, sin recortes); export A4 (595 × 841,9 pt) correcto. Resultado en `docs/capturas/qa_results.json`.
- **Flujo IA real (Ollama + `qwen3-vl:4b-instruct`, CPU):** traducción completa del CV aplicada a la capa EN (101/101 campos) y análisis de sugerencias con JSON válido (puntuación 75/100, 4 hallazgos, quick wins, headline/resumen propuestos). Tiempos medidos en este equipo (i5-1135G7, 11,8 GB, sin GPU dedicada): ~140 s la traducción completa por lotes y ~196 s un análisis de sugerencias.
- **Evidencia visual:** `docs/capturas/cv_ui_oscuro.png`, `cv_ui_claro.png`, `cv_ui_apariencia.png`, `cv_ui_ia_local.png`, `cv_ui_1366.png`, `cv_paletas_11.png`, `cv_fuentes_muestra.png`, `cv_en_ats_pagina1.png`, `cv_en_visual_pagina1.png`.

### 13.2 Hallazgos corregidos

| ID auditoría | Estado | Qué se hizo |
|---|---|---|
| **P1-01** | **Corregido (núcleo)** | `validate_master_structure()` valida tipos de `personal`/`sections`/`items`/`skills`/`presets`; `PUT /api/cv`, `/api/export`, `/api/import/json`, `/api/ats-audit` y `restore_backup` rechazan payloads inválidos con 422/400 sin tocar los datos; `load_master_data()` recupera el **respaldo válido más reciente** si el JSON está corrupto, avisa en `/api/cv` (`storageWarning`) y conserva el archivo dañado; `resolve_cv` es defensivo ante listas mal tipadas. Test: `test_put_cv_rejects_invalid_structure`, `test_load_master_recovers_from_valid_backup`, `test_master_validation_rejects_broken_structures`. Queda pendiente un normalizador campo-por-campo (reparar en vez de rechazar). |
| **P1-02** | **Corregido** | Los autosaves crean como máximo **1 respaldo cada 90 s** (`AUTOSAVE_BACKUP_MIN_INTERVAL_SEC`); las acciones destructivas envían `backupLabel` (`delete_section/item/skill/preset`) y **siempre** respaldan; import/restore ya lo hacían. Test `test_backup_snapshots_are_throttled_not_per_keystroke`. |
| **P1-03** | **Corregido** | `verify_pdf_content()` extrae el texto real del PDF y comprueba nombre, titular, resumen, títulos/ATS, ítems, viñetas y habilidades; `/api/export` devuelve `warnings` y la UI los muestra en el toast. Normalización tolerante a saltos de línea tras guion (caso Verdana) con test propio. Cubierto por `test_export_with_new_palettes_and_fonts_has_no_clipping`. |
| **P2-01** | **Corregido en las superficies señaladas** | Se escaparon con `escHtml()` los datos del CV en auditoría ATS, chips de keywords, banners de preset, preview de habilidades, respaldos, mensajes de error de importación/foto/QR/IA. No se añadió CSP (queda abierto). |
| **P2-05** | **Corregido** | `requirements-dev.txt` (pytest, opencv-headless, numpy, requests) + sección de pruebas en README. |
| **P2-06** | **Corregido** | Import JSON maneja archivo no UTF-8/JSON roto → 400 con mensaje claro; test `test_import_json_with_broken_file_returns_400`. |
| **P2-07** | **Corregido (datos)** | Se completaron los overrides ES de `preset-manufactura` con los textos por defecto (migración con respaldo `fix_preset_overrides`); el preset vuelve a cambiar titular/resumen en español y el test existente ahora verifica contenido real. |
| **P2-10** | **Corregido (loopback)** | `before_request` valida `Host` y `Origin` cuando la app arranca en loopback (bloquea DNS rebinding/CSRF de origen ajeno); si se expone con `--host` se imprime aviso de que no hay autenticación. Sin token de sesión (abierto). |
| **P2-12** | **Corregido (mitigación)** | `validate_endpoint()` solo permite `http(s)` sin credenciales y hosts loopback/privados (127.0.0.1, localhost, 10/8, 172.16–31, 192.168/16); `CV_AI_ALLOW_REMOTE=1` permite remotos de forma explícita; `allow_redirects=False` en todas las llamadas. Decisión documentada: la configuración de IA sigue viviendo en `master.ai` (viaja en backups) pero un JSON importado ya no puede apuntar la app a un servidor externo. Tests `test_ai_endpoint_allowlist_blocks_remote_hosts`, `test_routes_include_new_ui_and_ai_endpoints`. |
| **P2-13** | **Parcial** | Modales con `role="dialog"`, `aria-modal`, `aria-label`; botones ✕ con nombre accesible; pestañas con `aria-selected`/`aria-controls`; `Esc` cierra modales; `Ctrl+Shift+T` implementado. Falta focus-trap, teclado para reordenar secciones e `aria-labelledby`. |
| **P2-14** | **Corregido** | `node --check` OK; la UI arranca sin `TypeError` (DOM dump verificado: 11 tarjetas de paleta, 13 fuentes, 3 presets, 3 modelos IA, telemetría y preview); bindings retirados eliminados (`#sel-layout-palette`), `renderAllEditors` completo; tests de humo de nuevas rutas/controles. |
| **P3-01** | **Parcial** | Listado de respaldos y orden cronológico a prueba de carreras (`FileNotFoundError` tolerado). Sigue sin lock de exportación (P2-02). |
| **P3-03** | **Corregido** | El fallo de QR ahora muestra toast con el error del servidor. |
| **P3-04** | **Corregido** | `/api/cv` y `/api/photo/preview` toleran foto corrupta (placeholder + aviso) sin tumbar la carga. |
| **P3-08** | **Corregido (higiene)** | `.gitignore` con `data/`, `*.pdf`, `__pycache__`, `.pytest_cache`, etc. |
| **P3-13** | **Corregido** | La oferta laboral se trunca a 20 000 caracteres. |
| **P3-14** | **Corregido** | Test que verifica que cada id de `PALETTE_IDS`/`FONT_IDS` existe también en CSS y en el catálogo JS. |

### 13.3 Hallazgos abiertos (no bloquean el uso)

- **P2-02:** exportaciones concurrentes sin lock (dos pestañas/doble clic). Mitigación actual: los botones de auditoría se deshabilitan mientras corren; export no.
- **P2-03:** sin debounce/memoización del auto-layout; al cambiar paleta/fuente se recalcula todo (aceptable con este CV; recomendable si el CV crece).
- **P2-04:** `resolve_cv` sigue duplicado Python/JS sin test de paridad.
- **P2-08:** `page2Style` sigue sin aplicarse cuando la página 2 tiene contenido de sidebar.
- **P2-09:** autosave sin flush en `pagehide`/reintentos.
- **P2-11:** límites de píxeles de imágenes y validación por magic bytes.
- **P2-13:** focus-trap y reordenamiento por teclado.
- **P3-05/P3-06/P3-12:** redondeo A4 (QA manual OK), fallback `--headless`/navegador configurable, logging a archivo.
- **Decisión de diseño pendiente:** mover `ui`/`ai` fuera de `cv_master.json`; el tema ya prefiere `localStorage` y se aplica antes del paint, y los endpoints de IA están acotados por allowlist.

### 13.4 Cambios de catálogo y hallazgos de la verificación visual

- **Bahnschrift se retiró del catálogo.** Se comprobó con Edge headless que Edge/Chromium **no embebe** esa fuente variable en el PDF (cae a Segoe UI; el PDF solo listaba `SegoeUI`). Fue sustituida por **Century Gothic** (embebida correctamente, `CenturyGothic-*` en `page.get_fonts()`), manteniendo 13 fuentes y actualizando catálogo CSS/JS, whitelist Python, tests, README y este documento. **En la segunda iteración (ver §14.3) el catálogo se reemplazó por las 10 fuentes recomendadas para currículums.**
- **Falso positivo de verificación corregido:** con Verdana (más ancha) el titular se parte como `Full-
Stack`, y la comparación inicial lo marcaba como faltante; ahora `_fold_text()` normaliza guion + salto de línea. Con ese ajuste, las 13 fuentes dan verificación OK.
- **Contraste de la plantilla clara:** revisada visualmente (`cv_paletas_11.png`); se tokenizó además el separador residual de `.cv-skill-level-item` (`--cv-side-line`) que en la plantilla clara casi desaparecía.
- **Plantilla `sand_terracotta`:** única plantilla de superficie de marca clara; tokens `--cv-side-*` y `--cv-photo-*` cubren texto, etiquetas, chips y foto sin romper el resto.

### 13.5 Checklist §8.7 actualizado

| Ítem | Estado |
|---|---|
| 1. `pytest` baseline + nuevos verdes | ✅ 20/20 |
| 2. `node --check` | ✅ 2/2 |
| 3. Arranque limpio sin errores de binding | ✅ verificado con DOM dump y capturas |
| 4. Export ES/EN × presets × font/paleta | ✅ 11 paletas, 13 fuentes, EN y A4 verificados |
| 5. Tema claro/oscuro/sistema persistente | ✅ capturas y `localStorage` + `master.ui.theme` |
| 6. 13 fuentes aplican a ambos PDFs | ✅ embebidas y verificadas |
| 7. 11 paletas aplican al Visual y ATS neutro | ✅ matriz QA |
| 8. IA apagada no bloquea; endpoint no-loopback rechazado; solo capa EN | ✅ probado con endpoints falsos y con Ollama real |
| 9. Import de JSON antiguo/inválido | ✅ migración a `version: 2` + 422/400 |
| 10. Autosave con flush semántico | ⚠️ respaldos y validación OK; falta flush al cerrar (P2-09) |
| 11. Master corrupto → recuperación | ✅ test dedicado |
| 12. README, requirements, `.gitignore`, docs | ✅ actualizados |

### 13.6 Inventario de archivos modificados o nuevos en esta iteración

- **Nuevos:** `services/local_ai.py`, `docs/AUDITORIA.md` (este documento), `requirements-dev.txt`, `.gitignore`, `docs/capturas/*` (9 PNG + `qa_results.json`).
- **Modificados:** `app.py`, `services/storage.py`, `services/pdf_exporter.py`, `templates/index.html`, `static/css/app.css`, `static/css/cv_print.css`, `static/js/app.js`, `static/js/cv_renderer.js`, `tests/test_suite.py`, `requirements.txt`, `README.md`, `data/cv_master.json` (migración a `version: 2` + `fontFamily`/`ui`/`ai`/`_meta`, con respaldos previos en `data/backups/`).

---

*Fin de la adenda de cierre.*

---

## 14. Segunda iteración: armonización del layout, 10 fuentes recomendadas y plantillas de diseño

> **Corte:** 2026-11-23, 11:17–11:55 (America/Santiago). Continúa el trabajo del §13 con tres pedidos: (a) armonizar la disposición de ambos currículums, (b) reemplazar el catálogo tipográfico por las **10 fuentes mejor recomendadas para un CV**, ordenadas de más a menos recomendada, y (c) añadir **más plantillas de diseño (layout) para el CV con foto**. Todo fue implementado y verificado con la misma red de seguridad (tests + matriz de exportación + capturas).

### 14.1 Resultado

- **Layout armonizado** en CV Visual y CV ATS (se eliminó la línea decorativa pegada a la foto, se unificó el ritmo vertical, se equilibraron columnas y se alinearon viñetas/fechas). El caso que motivó el pedido ya no existe: la barra lateral comienza con aire sobre la foto.
- **Catálogo de 10 fuentes** ordenado por recomendación, con `#1 Calibri` como fuente por defecto; ranking visible en el selector y en la galería, con detección de disponibilidad (Garamond).
- **7 plantillas de diseño** (6 nuevas + Adaptativo) para el CV con foto: barra lateral clásica o derecha, banner horizontal, cabecera centrada, banda editorial y editorial clara con foto a la derecha.
- **Suite: 22/22 tests** (`python -m pytest tests/test_suite.py -q`, ~34 s).
- **Matriz QA**: 11 paletas, 10 fuentes (las 10 embebidas en el PDF), 7 plantillas, export EN y A4 → todo 1 página, verificación de contenido OK y **0 warnings**. Evidencia en `docs/capturas/qa_results.json`.

### 14.2 Armonización del layout

Cambios aplicados en `static/css/cv_print.css` (afectan al CV Visual y al CV ATS):

1. **Barra lateral:** se eliminó el pseudo-elemento `.cv-sidebar::before` (la línea de 1 px que quedaba a 12 px del borde superior y muy cerca de la foto, reportada por el usuario). Ahora la foto respira: `--pad-side` sube a `26px 20px 22px` (balanced), la foto tiene `margin: 6px 0 3px`, y los bloques (contacto, habilidades, QR) conservan una separación de `13px` con títulos a `9px` del contenido.
2. **Ritmo vertical unificado:** cabecera principal con 10 px de padding inferior y `--gap-sec` de margen; títulos de sección con 5 px bajo la línea y 9 px hasta el contenido; ítems separados por `--gap-item` y subtítulo a 4 px de las viñetas; tarjetas de proyecto con `9px 12px` de padding.
3. **Viñetas con alineación real:** `.cv-bullets li` pasó de `text-indent` a **flex** (marca de 9 px + texto), de modo que la segunda línea de una viñeta queda alineada con la primera. En el ATS se mantuvo flujo inline (necesario para que `**Categoría:**` no se parta en columnas) pero con `margin-bottom` e `interlineado` ajustados.
4. **Fechas y cifras:** `font-variant-numeric: tabular-nums lining-nums` en `.cv-item-date` y `.cv-ats-item-date` (Georgia usa cifras old-style y las columnas de fechas se desalineaban).
5. **ATS:** paddings `38/46/34`, cabecera con 14 px de separación, títulos de sección a 8 px del contenido, ítems a 9 px, viñetas a 1,38 de interlineado y filas de educación a 4 px. Se mantuvo en 1 página.
6. **Equilibrio del auto-layout:** al subir el espaciado, el motor llegó a migrar «Formación Académica» al sidebar dejando el cuerpo principal al ~76 %. Se recortaron ~20 px de espaciado interno (márgenes de sección/cabecera/tarjetas) para que el contenido **quepa equilibrado sin migración**: la telemetría pasó a «Sidebar … en 1 página con densidad equilibrada» (98 %) y la formación vuelve al cuerpo principal.
7. **Cabeceras de banner:** paddings 22/30, gap 20 px entre foto y texto, nombre a 19,5 pt y contacto con `row-gap` 5 px; la página 2+ tiene 12/30 px de cabecera y 22–26 px de cuerpo.

> Las plantillas de diseño (§14.4) reutilizan estas medidas; el host de medición incluye tanto la clase de plantilla como la de fuente, por lo que medir y exportar siguen coincidiendo.

### 14.3 Tipografías: investigación, ranking y catálogo definitivo

**Método y evidencia (investigación web, 2024–2025).** Se cruzaron 11 fuentes independientes de guías de empleo/ATS (TopResume, Indeed, Jobscan, Resume.io, Microsoft Word, Zety, The Muse, Resume Genius, Adecco, Enhancv, LinkedIn/Pulse) con la encuesta de **Creative Fabrica (sept. 2024, n=1.003 hiring managers)** y las entrevistas de **Enhancv (2025, n=25 reclutadores)**. Hallazgo relevante: **no existe evidencia de que un parser ATS rechace un CV por tipografía** (los ATS leen la capa de texto); lo que rompe la extracción son fuentes decorativas, rasterizadas o **variables**. Por eso se fijó una restricción dura: **solo fuentes estáticas instalables/estándar**, sin fuentes variables.

**Ranking final aplicado (orden del selector, de más a menos recomendada):**

| # | Familia CSS | Tipo | Por qué está ahí | Evidencia principal |
|---|---|---|---|---|
| 1 | **Calibri** | Sans | Máxima coincidencia entre guías (11/11), default de Word, compacta: permite 11 pt reales sin desbordar. **Default de la app.** | [TopResume](https://topresume.com/career-advice/best-fonts-for-resume), [Jobscan](https://www.jobscan.co/blog/best-fonts-resume-ats-recruiter/), [Microsoft Word](https://word.cloud.microsoft/create/en/blog/best-resume-fonts/) |
| 2 | **Arial** | Sans | 11/11 y #2 en la encuesta; clones métricos en todas las plataformas → máxima compatibilidad ATS/DOCX. | [TopResume](https://topresume.com/career-advice/best-fonts-for-resume), [Indeed](https://sg.indeed.com/career-advice/career-development/best-font-for-resume), [Creative Fabrica](https://www.creativefabrica.com/the-artistry/fonts-and-digital-designs/study-hiring-managers-rank-popular-resume-fonts/) |
| 3 | **Cambria** | Serif | 10/11; serif diseñada por Microsoft para pantalla. Mejor relación evidencia/digital. | [Jobscan](https://www.jobscan.co/blog/best-fonts-resume-ats-recruiter/), [TopResume](https://topresume.com/career-advice/best-fonts-for-resume) |
| 4 | **Georgia** | Serif | 7/11; alternativa cálida a Times, muy buena lectura en pantalla y papel. | [The Muse](https://www.themuse.com/advice/finally-the-answer-to-how-much-does-my-resume-font-matter), [Jobscan](https://www.jobscan.co/blog/best-fonts-resume-ats-recruiter/) |
| 5 | **Garamond** ⚠️ | Serif | 10/11 en guías; la serif "elegante" más recomendada. **No viene en Windows limpio** (Office); la app la **detecta** y solo la habilita si está instalada. | [Microsoft Word](https://word.cloud.microsoft/create/en/blog/best-resume-fonts/), [TopResume](https://topresume.com/career-advice/best-fonts-for-resume), [Microsoft: ficha Garamond](https://learn.microsoft.com/en-us/typography/font-list/garamond) |
| 6 | **Times New Roman** | Serif | 9/11 y **#1 en la encuesta de hiring managers**, con señal mixta entre guías modernas → se ofrece pero no como default. | [Creative Fabrica](https://www.creativefabrica.com/the-artistry/fonts-and-digital-designs/study-hiring-managers-rank-popular-resume-fonts/), [TopResume](https://topresume.com/career-advice/best-fonts-for-resume) |
| 7 | **Verdana** | Sans | 5/11; legibilidad máxima en pantalla. Contra: es ancha y reduce caracteres por línea. | [TopResume](https://topresume.com/career-advice/best-fonts-for-resume), [Jobscan](https://www.jobscan.co/blog/best-fonts-resume-ats-recruiter/) |
| 8 | **Trebuchet MS** | Sans | 2/11; humanista con personalidad, buena para CV visual. | [TopResume](https://topresume.com/career-advice/best-fonts-for-resume), [Resume.io](https://resume.io/blog/what-is-the-best-font-to-use-in-a-resume) |
| 9 | **Candara** | Sans | 1/11, pero recomendada por Microsoft y garantizada en Windows Vista→11. | [Microsoft Word](https://word.cloud.microsoft/create/en/blog/best-resume-fonts/), [Lista de fuentes de Windows 11](https://learn.microsoft.com/en-us/typography/fonts/windows_11_font_list) |
| 10 | **Tahoma** | Sans | 1/11; la sans más compacta del sistema, útil para CV densos de una página. | [Jobscan](https://www.jobscan.co/blog/best-fonts-resume-ats-recruiter/), [Enhancv](https://enhancv.com/blog/ats-friendly-fonts/) |

**Descartadas deliberadamente:** Helvetica (en Windows se resuelve como Arial), Aptos (solo Microsoft 365), Lato/Roboto/Open Sans/Montserrat y demás Google Fonts (requieren descarga, romperían el modo offline y la medición), Bahnschrift/Segoe UI Variable/Sitka/Aptos (variables: el motor PDF no las embebe; [Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/5786028/bahnschrift-font), [análisis de PDFs de Chromium](https://formfeed.dev/blog/fonts-in-headless-chromium)), Palatino/Book Antiqua/Century Gothic (evidencia escasa o de Office) y fuentes display/decorativas.

**Cambios de implementación:**
- Catálogo de **10 ids** ordenados por ranking en `cv_renderer.js`, `storage.FONT_IDS`, CSS y `#sel-font-family`; el selector muestra `#1 · Calibri … #10 · Tahoma` y la galería muestra el puesto con un badge.
- Default de la app cambiado a **Calibri**; los datos con fuentes retiradas (p. ej. Century Gothic de la iteración anterior) **migran automáticamente a Calibri** al cargar.
- **Disponibilidad:** `CVRenderer.fontAvailable()` mide la familia en un canvas contra tres genéricos; si no está instalada (caso típico de Garamond sin Office), la opción se muestra como «No instalada», deshabilitada, y con aviso al intentar elegirla.
- **Extracción ATS:** `font-variant-ligatures: none` en `.cv-sheet-root` y `.cv-ats-page` para que `fi/fl/ffi` no rompan palabras clave; cifras `lining-nums` para que las fechas no se desalineen con Georgia.
- Verificación real: las **10 fuentes quedaron embebidas** en el PDF (`page.get_fonts()`), incluidas Garamond (`Garamond-*`) y Times (`TimesNewRomanPSMT`).

### 14.4 Plantillas de diseño para el CV con foto

Nuevo `layout.template` (7 opciones) independiente de paleta y tipografía; el CV ATS no cambia (siempre lineal):

| id | Nombre | Disposición |
|---|---|---|
| `auto` | **Adaptativo (recomendado)** | Cascada actual: barra lateral → migración → banner → multipágina. |
| `sidebar_left` | **Clásico lateral** | Barra lateral oscura a la izquierda con foto, contacto y habilidades. |
| `sidebar_right` | **Lateral derecho** | Espejo del clásico: barra lateral a la derecha y contenido a la izquierda. |
| `banner` | **Banner horizontal** | Cabecera oscura con foto a la izquierda, nombre/titular y contacto en línea. |
| `banner_center` | **Cabecera centrada** | Foto circular centrada, nombre y contacto centrados; cuerpo a todo ancho. |
| `band` | **Banda editorial** | Banda a sangre con foto enmarcada, barra de acento junto al nombre y borde inferior grueso. |
| `header_photo_right` | **Editorial clara** | Cabecera clara con nombre a la izquierda y foto a la derecha; cuerpo a todo ancho. |

**Implementación y puntos críticos resueltos:**
- El catálogo vive en `cv_renderer.js` (`TEMPLATES`, `safeTemplate`, `templateDef`), se valida en `storage.TEMPLATE_IDS`/`apply_defaults`/`resolve_cv` y se elige en una galería con miniaturas en *Apariencia*.
- **Medición WYSIWYG:** `createMeasureHost()` recibe también la plantilla (`template-*`) además de paleta/fuente; de lo contrario se mediría una cabecera y se imprimiría otra.
- **Plan forzado:** con plantilla distinta de `auto`, `computeTemplatePlan()` evalúa la geometría elegida, prueba densidad compacta si no cabe y cae a multipágina; nunca ignora el contenido para forzar una sola hoja.
- **Sidebar derecha:** se resuelve con `flex-direction: row-reverse` y borde izquierdo; las mediciones son simétricas, por lo que no cambia la paginación.
- **Cabeceras nuevas:** `banner_center`, `band` y `header_photo_right` usan HTML/CSS propios dentro del mismo pipeline de medición/paginación; la página 2+ mantiene su cabecera compacta.
- **Verificación:** las 7 plantillas exportan 1 página con integridad OK y `warnings: []` (`docs/capturas/cv_plantillas_7.png`).

### 14.5 Verificación ejecutada

- `python -m pytest tests/test_suite.py -q` → **22 passed** (se añadieron: catálogo de 10 fuentes ordenado y 7 plantillas, export por 4 plantillas de diseño, export con Garamond condicional, y tolerancia de los tests a los saltos de línea que introduce cualquier fuente).
- `node --check` OK en `app.js` y `cv_renderer.js`.
- Matriz QA completa contra un servidor aislado (datos temporales, sin tocar el CV real): 11 paletas + 10 fuentes + 7 plantillas + EN + A4 → **OK global**; `docs/capturas/qa_results.json`.
- Capturas actualizadas en `docs/capturas/`: `cv_ui_oscuro.png`, `cv_ui_claro.png`, `cv_ui_apariencia.png`, `cv_ui_ia_local.png`, `cv_paletas_11.png`, `cv_fuentes_muestra.png` (10 fuentes), `cv_plantillas_7.png` (7 layouts), `cv_en_*_pagina1.png`.
- Migración de los datos reales con respaldo `cv_master_*_migrate_10_fuentes_plantillas.json`: se conservaron preset activo (Manufactura), paleta (Pizarra & Ámbar) y tema claro; la fuente Century Gothic (retirada) migró a **Calibri** y se añadió `template: "auto"`.

### 14.6 Pendientes de esta iteración

- Las plantillas nuevas se validaron con el CV actual (1 página); con contenido muy extenso caen a multipágina o a densidad compacta por diseño (no recortan).
- No se implementó una miniatura en vivo de la plantilla con los datos reales (las miniaturas son esquemáticas con los colores de la paleta); una vista previa de la propia hoja ya está en el panel derecho al elegir.
- Siguen abiertos los hallazgos no incluidos en §13.3 (lock de exportación, debounce del auto-layout, paridad `resolve_cv` Python/JS, `page2Style`, flush del autosave, límites de imagen, focus-trap).

---

*Fin de la segunda iteración.*
