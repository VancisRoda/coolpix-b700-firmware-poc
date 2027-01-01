# Base modular de experimentación B700

La base construye imágenes locales desde la **V1.6 oficial exacta**. Combina diarios de cambios en código, recursos inicializados y ampliaciones acotadas de secciones. Cada componente tiene una identidad verificable; el generador rechaza conflictos y audita el archivo combinado. El comando de construcción termina en un archivo local y su informe.

La B700 estudiada tiene comprobado físicamente el parche individual `ptp-remap`: la petición USB +1666 pasó a devolver +2000 y después se restauró cero. **Los perfiles nuevos de esta página todavía no se instalaron.** La ejecución de instrucciones y recursos acredita los caminos probados en el laboratorio; quedan pendientes arranque, pantalla, ajustes retenidos y capturas. [Evidencia física](../evidence/ptp_remap_postflash.json).

## Perfiles actuales

| Perfil | Contenido | SHA-256 del archivo completo |
| --- | --- | --- |
| `nikon-ui-v1` | Marcador en el recurso inglés que devuelve la función nativa de Nikon | `ca064df44fd3c72155dc9db53f271876e330e8d3ec7b9cb317ee875ecb018130` |
| `nikon-exposure-v2` | Marcador, control ordinario ±2333, las dos rutas de confirmación y widget real ±2.3 | `7f6013d89c10fa395f5c992d3f333fc329cfc54a773797e8a7b993a4fc9c458e` |
| `nikon-exposure-v3` | Marcador y escala ordinaria completa ±3 EV con 13 posiciones de medio EV | `4561fc05358b0d2be7875778551ebb26c42b5da8db636a5df874681e4a10eeef` |
| `nikon-fn-aeb-v2` | Marcador y décima asignación Fn para AEB, con exposición y separaciones stock | `1e32754c6337949b3d851a349a343c3af9322aadcaa2eb779f4ef814d47b869a` |
| `nikon-toolbox-v2` | Exposición v2, AEB ±2.0 en la tercera opción, apagado de 60 minutos, recursos coordinados en 37 tablas de idiomas y rama nominal de vídeo 95000 | `97c766daf41ff9627485538af15895b1d54246f6f91752cc5b479e5343a7b975` |
| `nikon-toolbox-v3` | Toolbox v2 más la nueva asignación Fn AEB y su selector localizado | `86d35e2324eba2a181f20fcb76bc28b16cbe92ee0d79af4db6ed3e12bab350ef` |
| `nikon-toolbox-v4` | Escala de medio EV ±3, AEB ±2.0, apagado de 60 minutos, rama de mayor tasa y acceso Fn AEB | `ed093fbb2d9e5dab0718305cc051cc21dec664d30c4e172ac1d5b4bfc03bbefb` |

Los nombres identifican revisiones del laboratorio. Los metadatos de firmware siguen diciendo V1.6. Los archivos se obtienen aplicando el código publicado a una copia propia del firmware oficial; el repositorio no distribuye imágenes Nikon.

Los dos perfiles v2 se ejecutaron **desde sus archivos combinados reales**, después de comprobar el hash y expandir sus recursos empaquetados. Las pruebas cubren llamadas completas PTP de exposición, las 256 rutas inversas de flash con sus flags, la segunda tabla de confirmación, AEB, temporizador y parámetros de vídeo. El verificador de recursos también ejecuta el formateador ASCII del widget y consulta las etiquetas localizadas mediante el getter original. [Exposición: control](../evidence/nikon_exposure_v2_combined_probe.json) y [recursos](../evidence/nikon_exposure_v2_runtime_probe.json); [Toolbox: control](../evidence/nikon_toolbox_v2_combined_probe.json) y [recursos](../evidence/nikon_toolbox_v2_runtime_probe.json).

La escala alternativa ±3 reemplaza los pasos de un tercio por pasos de medio EV. Sus perfiles también tienen comprobaciones sobre los archivos reales: [Exposición v3: control](../evidence/nikon_exposure_v3_combined_probe.json) y [widget](../evidence/nikon_exposure_v3_runtime_probe.json); [Toolbox v4: control](../evidence/nikon_toolbox_v4_combined_probe.json) y [recursos](../evidence/nikon_toolbox_v4_runtime_probe.json). Los accesos Fn de [Fn v2](../evidence/menu_mods_nikon_fn_aeb_v2_post_repack_lab.json), [Toolbox v3](../evidence/menu_mods_nikon_toolbox_v3_post_repack_lab.json) y [Toolbox v4](../evidence/menu_mods_nikon_toolbox_v4_post_repack_lab.json) se comprobaron con llamadas SDK completas y el estado de sus recursos combinados.

## Componentes

| ID que se selecciona | Cambio y alcance comprobado |
| --- | --- |
| `nikon-firmware-label` | El recurso inglés `0x217` devuelve `Firmware POC v16`. La versión numérica permanece V1.6. |
| `nikon-exposure-widget23-v2` | Incluye el núcleo `exposure-core23-v2` y `exposure-alt-commit23-v2`. Reemplaza los dos extremos de las 13 posiciones por ±2333/códigos ±23 y coordina el widget ordinario. Conserva la ruta inversa del flash. |
| `exposure-halfstep30` | Alternativa completa ±3 en medios pasos: coordina las listas PTP, setter, getter, dos commits e inversa ordinaria y widget real. Preserva las rutas del flash y no consume ampliaciones. |
| `nikon-aeb13-labels` | La tercera secuencia AEB pasa a 0, −13, +13; coordina el texto ±1.3 en 37 tablas de idiomas. Alternativa a AEB ±2.0. |
| `nikon-aeb20-labels` | La tercera secuencia AEB pasa a 0, −20, +20; coordina el texto ±2.0 en 37 tablas de idiomas. |
| `nikon-autooff-all-labels` | Incluye `auto-off-60m`: reemplaza 1800 por 3600 segundos en setter e inversa y cambia la opción localizada de 30 a 60 minutos. La temporización real sigue sin medir. |
| `video-rate95` | Cambia una rama nominal 4K de 76000 a 95000 kbit/s. En el caso emulado al 100 % de calidad, el ajuste posterior del 96 % entrega 91200 al setter del codificador. Falta medir un clip de este candidato. |
| `movie-defaultcap-3600` | Cambia el selector de duración compartido de 1740 a 3600 segundos. Mantiene casos HS separados; otros límites de parada y tamaño de archivo siguen presentes. No demuestra una hora de grabación. |
| `fn-aeb-shortcut-gui-v2` | Agrega un décimo destino Fn para AEB. Reutiliza restricciones GUI, getter y setter completos de Nikon; los nueve destinos y subdiálogos originales tienen controles de regresión. Incluye 312 bytes de código propio y 612 bytes de tablas en ampliaciones acotadas. |
| `usb-remap` | Variante individual comprobada en cámara: petición +1666 → lectura +2000. Incompatible con los núcleos nuevos de exposición. |

El catálogo [mods/catalog.json](../mods/catalog.json) conserva dependencias, conflictos, diarios y nivel de evidencia de cada componente. Las alternativas AEB son excluyentes. El generador comprueba el contrato completo de cada tramo, incluidos los bytes que un componente conserva, para evitar que dos cambios parciales formen una tercera instrucción no revisada.

## Construcción

Obtené la [V1.6 oficial de Nikon](https://downloadcenter.nikonimglib.com/en/download/fw/440.html) y extraé `B700Update/firmware/firmware.bin`. La entrada aceptada tiene 20.854.528 bytes y SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`.

```powershell
python -m b700poc.modpack --list
python -m b700poc.modpack --stock "C:\ruta\firmware.bin" --profile nikon-toolbox-v2 --experimental --output "build\toolbox-v2\firmware.bin"
```

Para una combinación propia, usá `--feature` varias veces en lugar de `--profile`:

```powershell
python -m b700poc.modpack --stock "C:\ruta\firmware.bin" --feature nikon-firmware-label --feature nikon-autooff-all-labels --experimental --output "build\timer\firmware.bin"
```

Se exige una salida nueva. La auditoría registra los diarios y sus hashes, la selección resuelta, los cambios lógicos y el SHA-256 final. Cada componente se comprueba también por separado contra su resultado prefijado. Los seis registros conservan sumas válidas y los cinco ajenos a `main` permanecen idénticos.

`journal_sha256` identifica los bytes del archivo de diario usado en esa ejecución y puede variar entre LF y CRLF. `journal_json_sha256` identifica su contenido JSON con claves ordenadas, ASCII escapado y separadores compactos, independientemente de esos saltos de línea. El hash del firmware de salida permanece prefijado e idéntico entre plataformas.

Los recursos se editan después de su expansión; se recomprimen dentro de la asignación original y se vuelven a expandir para comprobar todos los bytes previstos. Las ampliaciones usan reservas tipadas con límites del siguiente segmento, en lugar de escrituras directas sobre descriptores o flujos comprimidos. [Secciones reales](RUNTIME_SECTIONS.md), [ampliaciones](LAYOUT_EXTENSIONS.md) y [revisión del generador](RUNTIME_BUILDER_REVIEW.md).

## Verificar el archivo construido

Con Python y las dependencias de análisis instaladas, extraé localmente el `main.payload` de la copia oficial:

```powershell
python -m pip install -r requirements-analysis.txt
python -m b700poc.inspect --firmware "C:\ruta\firmware.bin" --extract-main "build\main.payload"
python analysis/modpack_probe.py --stock-main "build\main.payload" --candidate "build\toolbox-v2\firmware.bin" --profile nikon-toolbox-v2 --json "build\toolbox-v2\control.json"
python analysis/runtime_gui_probe.py --candidate "build\toolbox-v2\firmware.bin" --profile nikon-toolbox-v2 --json "build\toolbox-v2\resources.json"
```

Estos verificadores exigen el hash del perfil elegido. La prueba del núcleo v2 fija explícitamente el modelo ARM926 para eliminar el supuesto de ISA que falló antes; esto no identifica el procesador físico de la cámara. La prueba de vídeo declara su helper de escena simulado. No emula el sensor ni la grabación en SD.

## Revisiones conservadas para estudiar fallos

`exposure-v2` tenía una relación asimétrica entre petición y lectura. `exposure-symmetric23` modificaba una conversión compartida y cambiaba los índices del flash. Los perfiles históricos Lab B, C, E, G e I que lo incluyen están superados. El núcleo aislado `exposure-core23` corrigió el flash, pero su `MOVW` falló en el control ARM926. `nikon-exposure-v1` incluye ese núcleo y también está superado. Se conservan para reproducir los hallazgos; la sucesión actual usa `exposure-core23-v2`, con `LDR` y literal.

Los rótulos UTF-16 de variantes anteriores tampoco acreditaban su uso por el widget ordinario. Los perfiles actuales cambian el recurso RAM y el widget ASCII que efectivamente devolvieron las funciones nativas. [Historia técnica de exposición](EXPOSURE_FEATURES_LAB.md).

## Estado retenido y futura prueba física

La escala ±2333 **reemplaza** los extremos ±2000. Mantiene 13 posiciones y los once valores intermedios. Los códigos antiguos ±20 guardados en ajustes no se migran: una prueba debe empezar con compensación cero y revisar estados retenidos después del reinicio. La exposición efectiva todavía debe medirse con capturas comparables.

La escala ±3 también conserva 13 posiciones, pero reemplaza la escala completa por medios pasos. Peticiones antiguas como ±333 o ±1666 dejan de ser válidas. Un código retenido fuera de la nueva grilla puede mostrarse como cero sin que su byte interno se haya migrado: comenzá en cero y revisá ajustes guardados. [Implementación y estado retenido de ±3](EXPOSURE_HALFSTEP30_LAB.md).

El apagado extendido tampoco migra un intervalo antiguo de 1800 segundos. Antes de instalar un candidato que lo incluya, seleccioná 1 minuto; después, elegí la nueva opción de 60 minutos. El temporizador de reproducción, los resúmenes con bitmap y los estados especiales no tienen una validación física nueva.

La rama de bitrate depende del formato, la región y el estado de escena. No está probado que cambie únicamente un framerate. El argumento nominal y el bitrate efectivo del archivo son magnitudes diferentes; buffers, encoder y escritura sostenida se deben evaluar en la cámara.

Antes de volver desde un perfil Fn a la V1.6 oficial, asigná **ambos botones Fn a funciones originales**. La lista oficial tiene nueve destinos; conservar el nuevo índice 9 dejaría un estado de cursor sin probar al reinstalar stock.

La [ruta SD observada](BUILD_AND_FLASH.md) describe el procedimiento usado antes. No hay recuperación B700 comprobada si deja de arrancar. Las versiones nuevas incluyen recursos repaquetados y cambios mayores que el byte probado físicamente. [Riesgos y reversión](RISKS.md).

## Fn, MODS y vídeo 4:3

La investigación de Fn ya identifica selección, arranque, propiedad SDK, recursos, tipos de fila y disponibilidad. GUI v2 agrega un décimo destino AEB en una tabla propia y utiliza el predicado original de Nikon para sus restricciones. Elimina una condición USB que no pertenecía al menú autónomo. Está integrado en `nikon-fn-aeb-v2` y `nikon-toolbox-v3`; permanece fuera de Toolbox v2 para conservar un escalón sin ampliaciones. El menú MODS con varias funciones continúa en desarrollo. [Laboratorio de menús](MENU_MODS_LAB.md).

Para ejecutar el verificador Fn sobre los recursos reales de un perfil construido:

```powershell
python analysis/extract_profile_runtime.py --candidate "build\fn\firmware.bin" --profile nikon-fn-aeb-v2 --extract-dir "build\fn\decoded"
python analysis/menu_fn_gui_v2_post_repack_lab.py --stock-main "build\main.payload" --candidate-main "build\fn\decoded\main.payload" --candidate-data "build\fn\decoded\data.payload" --journal patches/fn_aeb_shortcut_gui_v2_lab_v16.json --json "build\fn\fn-probe.json"
```

1280 × 960 a 30 fps con más escena vertical sigue siendo un objetivo. El candidato que cambia solo el destino del encoder estira una fuente 720p y queda fuera de estos perfiles. Las estructuras que resultaron asociadas a LCD/EVF tampoco prueban un límite del imager. La investigación continúa sobre la adquisición y el recorte reales. [Vídeo open gate](VIDEO_OPEN_GATE.md).
