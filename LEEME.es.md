# 🔬 COOLPIX B700: prueba de modificación del firmware V1.6

**Una B700 física actualizó de V1.0 a una V1.6 modificada, arrancó y devolvió por USB los datos alterados. El límite de exposición utilizable sigue en ±2 EV.** Es una prueba de que el firmware admite esta modificación concreta del paquete, no una función nueva lista para usar.

> [!CAUTION]
> **Es una mala idea probarlo en una cámara que quieras conservar.** Un firmware modificado puede dejarla inutilizable y no tenemos recuperación comprobada para la B700. Antes de instalarlo tenés que estar dispuesto a perder el equipo completo. No existe un porcentaje fiable de brickeo: una instalación exitosa no mide la seguridad para otras cámaras. [Riesgos](docs/RISKS.md).

## Resultado comprobado

- La cámara era V1.0. El único clip 4K analizado dio **74,7035 Mb/s** de vídeo H.264; no se cambió el bitrate.
- El candidato se construyó sobre el **firmware oficial V1.6**. Se cambiaron ocho bytes decodificados en dos tablas, sustituyendo ±2000 por ±2333 (milésimas de EV). SHA-256 exacto: `e624eedc951b9b6664cbd385349aad4f5fdf13be8333ee0e952c0ebabb82f9ef`.
- La B700 ofreció actualizar V1.0 → V1.6, terminó, arrancó y mostró V1.6. Por USB informó la nueva enumeración PTP `0x5010` con extremos ±2333.
- En modo P, el menú seguía llegando solo a **+2.0**. Una petición PTP de +2333 no se aplicó; +333 sí funcionó y se restauró a 0. **No hay ampliación práctica de exposición demostrada.**

## Generar el archivo exacto

Este repositorio **no contiene el BIN de Nikon**. Descargá la [V1.6 oficial desde Nikon](https://downloadcenter.nikonimglib.com/en/download/fw/440.html), aceptá sus condiciones y extraé `B700Update/firmware/firmware.bin`. La página de Nikon indica que su reproducción no está permitida, por lo que tampoco se publica el BIN modificado.

El script acepta **solo esa V1.6 oficial**, de 20.854.528 bytes y SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`:

```powershell
python -m b700poc.build --stock "C:\ruta\B700Update\firmware\firmware.bin" --output "build\firmware.bin"
```

También podés usar `build-poc.ps1`. El generador verifica los bytes esperados, las seis sumas del contenedor, las cinco secciones no modificadas y el hash exacto del candidato instalado en la prueba física. No descarga archivos ni se conecta a la cámara. [Instrucciones completas](docs/BUILD_AND_FLASH.md).

La instalación en hardware está documentada como experimento de alto riesgo. **La misma B700 permitió reinstalar la V1.6 oficial sobre la V1.6 modificada:** tras hacerlo, por USB volvió a anunciar los valores originales ±2000. Esto no equivale a recuperar una cámara que no arranca ni restaura la V1.0.

También se probó, **sin instalarlo**, un [paquete rotulado V1.7](docs/VERSION_PROBE.md). La pantalla de actualización mostró «Ver. 1.7», pero su contenido interno seguía siendo V1.6. Se retiró ese archivo de la SD y se restituyó la V1.6 oficial. La cámara permanece en V1.6 oficial.

Hay además [tres candidatos construidos solo fuera de la cámara](docs/EXPERIMENTAL_PATCHES.md): un rótulo inglés del menú y dos pruebas de la ruta PTP de exposición. Los diarios de bytes y hashes están publicados; ninguno fue instalado ni demuestra todavía un cambio de exposición real.

Hallazgos: [FINDINGS.md](docs/FINDINGS.md). Próximas pruebas: [NEXT.md](docs/NEXT.md). El proyecto no afirma prioridad ni afiliación con Nikon.
