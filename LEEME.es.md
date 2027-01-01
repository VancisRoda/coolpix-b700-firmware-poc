# 🔬 COOLPIX B700: laboratorio de modificaciones V1.6

**Una B700 física aceptó dos actualizaciones V1.6 modificadas y arrancó. La segunda cambió una ruta de control activa: al pedir +1⅔ EV por USB, ahora devuelve +2 EV; con la V1.6 oficial devolvía +1⅔ EV. El menú sigue limitado a ±2 EV.** Es una prueba funcional del parche, todavía sin ampliación práctica de exposición.

> [!CAUTION]
> **Es una mala idea probarlo en una cámara que quieras conservar.** Un firmware modificado puede dejarla inutilizable y no tenemos recuperación comprobada para la B700. Antes de instalarlo tenés que estar dispuesto a perder el equipo completo. No existe un porcentaje fiable de brickeo: una instalación exitosa no mide la seguridad para otras cámaras. [Riesgos](docs/RISKS.md).

## Nueva base modular

El [generador modular](docs/MODPACK.md) combina cambios de exposición y su widget Nikon real, mayor espaciado AEB, apagado de 60 minutos con recursos localizados y una rama nominal de bitrate 4K. Incluye una escala con extremos ±2⅓ y otra de [±3 EV en pasos de medio EV](docs/EXPOSURE_HALFSTEP30_LAB.md). Los perfiles conservaron la ruta inversa del flash y pasaron pruebas de instrucciones y recursos sobre sus archivos reales. **Todavía no se instalaron en la cámara.**

También se integró un décimo destino Fn para AEB que utiliza las restricciones del menú original y pasó llamadas SDK completas. Está en Fn v2 y Toolbox v3/v4. El menú MODS con varias funciones y el vídeo 1280 × 960/30 con más campo vertical siguen en desarrollo. El cambio de tamaño del encoder por sí solo estira la fuente y no cumple ese objetivo.

El [informe de investigación](docs/RESEARCH_REPORT.md) reúne resultados y correcciones. Las [secciones RAM](docs/RUNTIME_SECTIONS.md), el [laboratorio de exposición](docs/EXPOSURE_FEATURES_LAB.md), el [de menús](docs/MENU_MODS_LAB.md), el [de vídeo](docs/VIDEO_RESEARCH_LAB.md) y el [atlas parcial](docs/FUNCTION_ATLAS.md) permiten revisar cada camino y su evidencia. Se conservaron las variantes anteriores, incluido el fallo de compensación del flash y la instrucción rechazada en el control ARM926; el catálogo las marca como superadas.

## Resultado comprobado

- La cámara era V1.0. El único clip 4K analizado dio **74,7035 Mb/s** de vídeo H.264; no se cambió el bitrate.
- El candidato se construyó sobre el **firmware oficial V1.6**. Se cambiaron ocho bytes decodificados en dos tablas, sustituyendo ±2000 por ±2333 (milésimas de EV). SHA-256 exacto: `e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef`.
- La B700 ofreció actualizar V1.0 → V1.6, terminó, arrancó y mostró V1.6. Por USB informó la nueva enumeración PTP `0x5010` con extremos ±2333.
- En modo P, el menú seguía llegando solo a **+2.0**. Una petición PTP de +2333 no se aplicó; +333 sí funcionó y se restauró a 0. **No hay ampliación práctica de exposición demostrada.**
- Después de reinstalar la V1.6 oficial, se instaló una segunda V1.6 modificada con un solo byte de instrucción alterado. La cámara arrancó y respondió por USB. Una petición de +1666 milésimas de EV devolvió +2000; con la V1.6 oficial devolvía +1666. Se restauró la compensación a cero. [Registro sin datos personales](evidence/ptp_remap_postflash.json).

## Generar el archivo exacto

Este repositorio **no contiene el BIN de Nikon**. Descargá la [V1.6 oficial desde Nikon](https://downloadcenter.nikonimglib.com/en/download/fw/440.html), aceptá sus condiciones y extraé `B700Update/firmware/firmware.bin`. La página de Nikon indica que su reproducción no está permitida, por lo que tampoco se publica el BIN modificado.

El script acepta **solo esa V1.6 oficial**, de 20.854.528 bytes y SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`:

```powershell
python -m b700poc.build --stock "C:\ruta\B700Update\firmware\firmware.bin" --output "build\firmware.bin"
```

También podés usar `build-poc.ps1`. El generador verifica los bytes esperados, las seis sumas del contenedor, las cinco secciones no modificadas y el hash exacto del candidato instalado en la prueba física. No descarga archivos ni se conecta a la cámara. [Instrucciones completas](docs/BUILD_AND_FLASH.md).

Ese comando genera el **primer** parche, el de las tablas. Para reproducir el parche de un byte probado después, usá `--variant ptp-remap --experimental` y una ruta de salida nueva. [Variantes y hashes](docs/EXPERIMENTAL_PATCHES.md).

La instalación en hardware está documentada como experimento de alto riesgo. **La misma B700 permitió reinstalar la V1.6 oficial sobre la primera V1.6 modificada:** tras hacerlo, por USB volvió a anunciar los valores originales ±2000. Esto no equivale a recuperar una cámara que no arranca ni restaura la V1.0.

También se probó, **sin instalarlo**, un [paquete rotulado V1.7](docs/VERSION_PROBE.md). La pantalla de actualización mostró «Ver. 1.7», pero su contenido interno seguía siendo V1.6. Se retiró ese archivo de la SD y se restituyó la V1.6 oficial. Esa fue su situación antes de la prueba de un byte; ahora corre la V1.6 modificada `ptp-remap`.

Hay además [otros candidatos](docs/EXPERIMENTAL_PATCHES.md) para el menú y la exposición. Sus diarios de bytes y hashes están publicados; siguen sin una prueba física. El `ptp-remap` instalado verifica un cambio de control por USB, pero no una exposición superior a +2 EV.

Hallazgos: [FINDINGS.md](docs/FINDINGS.md). Próximas pruebas: [NEXT.md](docs/NEXT.md). El proyecto no afirma prioridad ni afiliación con Nikon.
