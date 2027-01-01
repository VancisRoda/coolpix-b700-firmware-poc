# Nikon B700 V1.6: base de modificaciones y evidencia de laboratorio

Fecha de corte: 31 de diciembre de 2026. Base pública de referencia: `269b7ef`. Los candidatos y análisis posteriores descritos aquí pertenecen al árbol de trabajo revisado; su integración y publicación siguen en curso. Este informe documenta una base experimental, no la terminación del objetivo de una B700 con nuevas funciones de captura.

## Executive Summary

La modificación del firmware ya produjo un cambio verificable en una B700: con la V1.6 oficial, una petición USB de compensación +1666 devolvió +1666; después de instalar un candidato de un byte, la misma petición devolvió +2000. Ambas pruebas terminaron restaurando y leyendo cero. Esto acredita un cambio del camino de control ejecutado en ese equipo; no acredita más rango de exposición ni una variación medida de la imagen. Es el único candidato instalado con comprobación funcional física que respalda este informe. [11][12]

La base posterior permite estudiar cambios más amplios mediante diarios de bytes, comprobaciones de identidad y ejecución de instrucciones nativas. La extracción de las secciones inicializadas `.data` y `.prog` permitió reemplazar supuestos sobre textos y direcciones de RAM por recursos y funciones reales. Se verificaron recursos de Nikon, conversiones de exposición, alternativas de espaciado AEB y un temporizador de apagado ampliado. Todos esos resultados posteriores siguen siendo de laboratorio. [17][19][20][26][27]

Dos errores anteriores resultaron decisivos: una conversión compartida alteraba también la compensación del flash y un getter nuevo usaba `MOVW`, rechazado por el modelo explícito ARM926. La revisión preferida mantiene la ruta de flash original y carga la constante mediante `LDR`; su hash comienza por `481fde4c`. La identidad del procesador principal físico continúa sin establecerse. [17][18]

En vídeo, la rama nominal de 95000 kbit/s llega como 91200 al setter del codificador en el caso 4K emulado. El cambio de límite por defecto a 3600 segundos no demuestra una hora de grabación. El experimento 1280 × 960 conserva una fuente de 1280 × 720: representa un estiramiento vertical, no open gate. El nuevo acceso Fn para AEB tiene rutas parciales verificadas, pero su integración completa y prueba en cámara están pendientes. No hay una probabilidad de brick calculable a partir de una sola unidad ni una recuperación B700 demostrada tras perder el arranque. [22][23][24][25][32]

## Introduction

El objetivo práctico es convertir modificaciones aisladas de la B700 en una base que permita incorporar funciones de forma incremental y evaluar sus efectos. Los intereses de captura son ampliar controles de exposición, estudiar el bitrate 4K y conseguir vídeo 4:3 de 1280 × 960 alrededor de 30 fotogramas por segundo con más escena vertical. El último objetivo exige distinguir el tamaño del archivo codificado, la ventana usada para producirlo y el campo de visión físico. El experimento geométrico disponible comprueba parte de la primera relación; no resuelve la última. [24][30]

La referencia de construcción es el firmware oficial V1.6 que Nikon ofrece para la B700. El laboratorio trabaja con una entrada de 20.854.528 bytes identificada por SHA-256 `668e1394091a9703368669711fe4aff2aab387dca97453dfd8b21dfa91cd04d6`. Esa identidad corresponde a la copia comprobada por el proyecto; no se presenta como un hash publicado por Nikon. Los generadores rechazan entradas diferentes y registran el resultado de cada candidato. La página oficial sigue siendo el punto de obtención del material original, que no se distribuye con este informe. [1][29]

Se emplean tres niveles de evidencia. La observación física comprende las lecturas USB antes y después del parche individual. La ejecución nativa acotada comprende funciones o tramos reales, cargados en un emulador con estados de entrada declarados. La inspección estática comprende tablas, referencias y límites de funciones que todavía necesitan una ejecución adecuada. Un hash o una suma de registros identifica una imagen; no acredita que arranque, y una etiqueta recuperada por una función nativa no acredita que se vea en la pantalla activa. [11][12][19][28][29]

Las fuentes públicas externas se limitan a documentación del fabricante, de Arm, de las herramientas y de implementaciones originales. La investigación P610 es un antecedente de método y de experimentación sobre otra cámara: no es una confirmación independiente de los cambios B700. La documentación del producto describe funciones stock; tampoco confirma los parches nuevos. Esta distinción evita contar varias páginas del mismo autor o varios resultados del mismo binario como tres replicaciones independientes. [1][2][3][4][14]

El alcance de esta entrega es el estado técnico observado hasta la fecha de corte. No declara que se hayan interpretado todas las funciones, implementado un menú MODS completo o validado en hardware los perfiles combinados. Los identificadores de candidatos antiguos se conservan para reproducir fallos y diferencias, pero la variante preferida de exposición es la revisión compatible con las formas de instrucciones probadas bajo ARM926. La integración Fn y la composición de nuevas versiones continúan fuera del conjunto físico ya demostrado. [17][25][28][32]

## Main Analysis

### Finding 1 — El cambio físico probado es específico y permite construir una referencia reproducible

La comparación más sólida del proyecto es pequeña y concreta. En la misma B700, la propiedad PTP `0x5010` aceptó una petición de +1666 y devolvió +1666 con V1.6 oficial. Tras la actualización comunicada por el propietario y la reconexión, la cámara informó V1.6 y esa petición devolvió +2000. En los dos casos el estado inicial fue cero, se escribió cero al terminar y se verificó la restauración. La evidencia posterior vincula además el candidato preparado en la SD con un hash exacto. Estas condiciones permiten atribuir el cambio de lectura al camino de control modificado con mucha más precisión que la mera presencia de «V1.6» en el menú. [11][12]

La modificación individual no supera el límite normal de +2 EV. Remapea una entrada que antes representaba aproximadamente +1⅔ a un código que el propio firmware ya usaba para +2. La lectura de +2000 es, por tanto, una observación de control; el registro declara expresamente que no se midió la exposición física. Para convertirla en una afirmación sobre captura harían falta imágenes comparables, luz estable y los datos de obturación, apertura e ISO que permitan separar una escritura de estado de una actuación posterior. Ese experimento aún no forma parte del resultado probado. [12]

El transporte también debe verificarse por etapas. Microsoft documenta una operación WPD que envía un bloque de comando MTP seguido de datos del host al dispositivo y otra que finaliza la transferencia y obtiene la respuesta. Esa separación explica por qué detectar una cámara, completar un envío y recibir una respuesta útil son observaciones distintas. La documentación establece el contrato de Windows; la prueba específica B700 está en los registros antes y después, no en la existencia del API. Del mismo modo, el código PTP original de libgphoto2 sirve como referencia de implementación, sin demostrar por sí solo que una opción remota concreta funcione en esta unidad. [7][8][9][11][12]

La construcción reproducible agrega un segundo tipo de control: cada diario expresa los bytes esperados antes de escribir y el resultado previsto. El generador puede rechazar un archivo de otro modelo o revisión, detectar dos escrituras incompatibles y comprobar un resultado combinado contra su hash. En las secciones de RAM repaquetadas, la auditoría también comprueba que el flujo nuevo quepa en la asignación original, que la expansión produzca los bytes propuestos y que las partes ajenas permanezcan intactas. Esas propiedades hacen el experimento revisable, aunque no sustituyen una ejecución completa del aparato. [20][29]

La separación entre identificación y funcionamiento importa incluso al hablar de reversión. Que una cámara acepte un paquete oficial o vuelva a informar V1.6 no equivale a leer y comparar toda su memoria de programa. Tampoco la existencia del actualizador demuestra que siga disponible si el equipo pierde el arranque. La evidencia física utilizada aquí es el cambio funcional del parche de un byte y su retorno de compensación a cero; ese retorno de ajuste no es una restauración del firmware oficial. No se presenta un método de recuperación desde una B700 que ya no arranca. [1][11][12]

El antecedente P610 ayuda a fijar el nivel de lenguaje admisible. Su autor publica un proyecto experimental sobre una cámara y un documento de validación que distingue confirmaciones de foco, apreciación visual y modelos de ejecución; además, aclara que sus pequeñas series no son un benchmark controlado stock frente a modificado. Esa disciplina es transferible como método. Sus resultados ópticos, archivos DNG y cifras de prueba no se transfieren a la B700, ni aportan una segunda unidad a este estudio. Presentarlos como corroboración física del nuevo bitrate o del objetivo 4:3 sería incorrecto. [3][4]

La consecuencia práctica es conservar la comparación mínima como referencia permanente y sumar experimentos separados. Un candidato de vídeo debe generar su propio clip de control; un candidato de exposición, sus propias capturas; un cambio de menú, observación de la ruta activa. Esta recomendación se desprende de la distancia observada entre archivos construidos, funciones emuladas y el único cambio físico disponible. Permite avanzar con modificaciones sustanciales sin convertir la aceptación de un paquete o una respuesta USB en una promesa sobre todas las funciones incluidas. [12][22][24][29]

### Finding 2 — Las secciones reales de RAM cambiaron la interpretación del firmware y de su interfaz

La imagen local contiene descriptores de secciones que relacionan un origen comprimido con una dirección y longitud de destino. La extracción reproducida de `.ROM.data` produjo 4.086.852 bytes para `.data` en `0xc0ceb800`; la de `.ROM.prog` produjo 63.232 bytes para `.prog` en `0xc10d1800`. Sus hashes expandidos se verificaron contra las salidas declaradas. El algoritmo utilizado en esta parte es descompresión LZSS ordinaria con límites de entrada y salida, no una deducción de código inexistente en las direcciones altas. Esta correspondencia hizo posible ejecutar funciones reubicadas con sus datos inicializados reales. [20]

El hallazgo resolvió un problema metodológico: una dirección de RAM que no figura como texto directo dentro del `main` no debe modelarse automáticamente como cero o como un helper desconocido. Había que reconstruir primero el estado que carga el propio diseño de secciones. El verificador ahora exige las imágenes exactas de `main`, `.data` y `.prog` para ejecutar la inicialización correspondiente. Esto es una mejora del modelo local, no una lectura del estado vivo de la cámara. Los registros de hardware, ajustes retenidos, tareas concurrentes y objetos creados después del arranque siguen siendo entradas diferentes. [20][21]

La interfaz proporcionó un ejemplo concreto. Los recursos activos de idioma están en la sección inicializada y la función nativa `0x00678674` devuelve sus textos. La prueba del archivo combinado expandió los bytes realmente empaquetados y recuperó «Firmware POC v16» mediante esa función; la misma comprobación recuperó textos de Fn y bracketing y dejó intacto el programa reubicado. En compensación ordinaria, el widget sigue otra ruta con cadenas ASCII y un formateador nativo. Editar una cadena UTF-16 encontrada en flash no demostraba que ese widget la utilizara. [19][20]

La diferencia entre compensación ordinaria y flash tiene su propio recorrido de interfaz. El widget ordinario queda asociado a un objeto y a índices de compensación que se verificaron con los códigos previstos, mientras que antiguos cambios de overlay y recursos correspondían a rutas compartidas o no establecidas. Separar el núcleo de control de su compañero de textos permitió mantener originales esas rutas dudosas y probar la selección del rótulo mediante el formateador real. El resultado es una prueba de recursos y selección; la pantalla física todavía debe confirmar que el modo de fotografía activo llega a esa ruta. [17][18][19]

Otra corrección afectó directamente al objetivo open gate. Las estructuras obtenidas a través de `0x004f4dd8` se habían interpretado como configuraciones de sensor. Con el programa y los datos reales se ejecutó su inicialización y aparecieron dos registros asociados a `JDI_30_92RGBW_LCD` y `CFM_02_VGA_EVF`, con IDs 0 y 16. El nombre de dispositivo, los callbacks y la inicialización sitúan esas estructuras en el contexto LCD/EVF. No es defendible convertir sus matrices de dimensiones en una imposibilidad del sensor. La corrección retira un obstáculo supuesto; tampoco demuestra un nuevo modo de lectura del imager. [21][30]

Los nombres de propiedades requieren la misma cautela. `CamSrCcdInfo`, `CamPhotosensorControl` y `CamPhotosensorSignal` aparecen con IDs `0x102`, `0x163` y `0x164` dentro de un diccionario tipado XML bajo `sxc`. La presencia de wrappers `Get`, `Set` y `Execute` prueba la estructura del diccionario. No establece una dirección de getter nativo, su firma, el tamaño de retorno ni el significado óptico exacto de “Photosensor”. Por eso no se implementó un volcado de bytes o una consulta supuestamente tipada a partir de esos nombres. [31]

El inventario automático aporta cobertura de navegación, pero no semántica exhaustiva. La instantánea revisada contiene 28.798 hipótesis de límites de funciones y declara que el análisis automático no terminó; solo una fracción tiene roles revisados. Las llamadas indirectas y regiones sin clasificar siguen pendientes. Ghidra ofrece un modo headless y parámetros de lectura para repetir análisis sin abrir una interfaz, pero su salida no convierte automáticamente cada límite propuesto en una función válida. Capstone permite revisar instrucciones y operandos; la ejecución local añade la comprobación del camino seleccionado y de sus datos. Son capas complementarias de evidencia. [6][16][28]

La conclusión de esta parte es operativa: la base dispone ahora de recursos Nikon reales, dos regiones reubicadas verificadas y un mapa parcial que ya corrigió interpretaciones equivocadas. La ampliación útil del atlas consiste en agregar roles respaldados por consumidores y productores identificados, no en presentar las 28.798 entradas como funciones comprendidas. En cada nueva modificación conviene registrar cuál de esas capas se ejecutó y qué estado todavía se proporcionó de manera sintética. [19][20][21][28]

### Finding 3 — Exposición, textos Nikon y Fn requieren cambios coordinados y controles de regresión

La compensación ampliada ilustra por qué un cambio funcional no se reduce a buscar un número. El candidato propone reemplazar los extremos ±2000 por ±2333, manteniendo trece posiciones de menú y los once valores intermedios. Los nuevos códigos compactos son ±23. El proyecto comprobó exhaustivamente los 65.536 valores de entrada signed-16 del bloque de setter de la familia anterior y ejecutó después llamadas completas de setter y getter para los trece valores canónicos. La revisión preferida agregó controles específicos de arquitectura y de separación de la ruta flash. No se obtuvo todavía una captura que confirme una exposición de ±2⅓ EV. [17][18]

El primer error importante fue modificar el cuerpo de conversión inversa compartido con compensación del flash. La prueba de regresión mostró que, en el candidato histórico, códigos flash ±20 podían terminar en el índice central 6. El núcleo aislado mantiene ese cuerpo original y desvía únicamente la entrada ordinaria `0x00174960` a un normalizador nuevo de 32 bytes, dentro del bloque de setter ya reescrito. Ese normalizador hace que los códigos ordinarios nuevos ±23 ocupen las posiciones extremas anteriores. La entrada flash `0x00174a28` conserva su recorrido stock. Los 256 códigos de byte y las condiciones de retorno se compararon para ambos caminos. [18]

El segundo error fue arquitectónico. La primera revisión aislada cargaba el positivo 2333 mediante `MOVW`; una prueba anterior en el modelo por defecto del emulador no había establecido compatibilidad con ARM926. El control negativo posterior rechazó esa instrucción usando explícitamente ese modelo. La revisión preferida sustituyó el punto por un `LDR` relativo al PC en `0x0010b4f4`, que lee el literal alineado 2333 en `0x0010bda4`. Se ejecutaron trece llamadas completas, muestras inválidas y todas las rutas inversas ordinarias y flash. El resultado pasa bajo ARM926 sin stubs de llamadas. Arm documenta ARM926EJ-S dentro de ARMv5TEJ; la prueba local no identifica con ello el procesador principal de la cámara física. [15][17]

El núcleo preferido tiene SHA-256 `481fde4c8ee8c7ff439c20a832ecfad6305b2fd6cfa9e99cfbb6993f2f188d22`. Conserva la corrección de la conversión compartida y cambia 166 bytes decodificados. El control negativo que conserva la variante `MOVW` evita perder la causa de la revisión: si un entorno futuro aceptara también esa variante bajo el supuesto modelo restrictivo, la prueba debería revisarse en vez de dar por demostrada la compatibilidad. Este uso de una variante que debe fallar ayuda a comprobar el propio instrumento de verificación. [17]

Los rótulos se tratan por separado. La interfaz ordinaria usa cadenas ASCII en `.data` y una ruta de selección y formateo distinta de los recursos antiguos de flash. El compañero de widget modifica sus extremos a +2.3 y −2.3, mientras que el núcleo controla códigos y valores. La evidencia de un archivo combinado anterior ejecuta el formateador y recupera los trece textos previstos desde sus bytes reales; esa prueba de interfaz no rehabilita el núcleo histórico incluido en aquel archivo. La revisión preferida debe conservar y repetir esa coordinación. Todavía falta acreditar el recorrido completo desde una pulsación de cámara, la persistencia tras reinicio y la reacción del sensor. [17][19]

El espaciado AEB es una modificación diferente. El código nativo usa tres tablas con desplazamientos `0,−3,+3`, `0,−7,+7` y `0,−10,+10`. Los candidatos reemplazan la tercera por ±13 o ±20, con sus respectivos textos. El comando original combina esos desplazamientos con la compensación ordinaria. Las pruebas incluyeron las tres fotos, las cuatro selecciones y los 256 valores posibles del índice de foto; los índices fuera de la secuencia mantienen la protección stock. Los totales aritméticos ensayados alcanzan ±36 o ±43 sin desbordar el byte firmado. Eso demuestra cálculo local, no una exposición física de esos totales. La documentación Nikon también describe restricciones de modo y la combinación de AEB con compensación ordinaria. [13][27]

La implementación de accesos Fn mostró otro supuesto incorrecto: la palabra intermedia de cada fila de asignación no era una clave de acción. El renderizador nativo la toma como ID de bitmap, pasa por `0x00678610` y construye un handle a partir de la tabla gráfica. Se comprobó ese recorrido con los nueve iconos stock y con el icono genérico «Fn» `0x1ac`; la decodificación acotada verifica sus 72 × 36 píxeles. La acción de la propuesta se deriva del índice guardado, su conversión a frame 22 y la propiedad SDK `0x144`. AEB ya tiene una definición nativa `0x115`, cuyo título recuperado es «Exposure bracketing», pero ese ID tampoco es una nueva clave Fn. [25][32]

La décima asignación tiene rutas de índice, getter y aplicación examinadas; la incorporación de filas, los textos de opciones y las restricciones de modo se están integrando. Debe describirse como un acceso nuevo en preparación, no como un botón MODS instalado. Reutilizar un bitmap Fn verificado resuelve la presentación de la fila sin inventar una acción inexistente; no resuelve por sí solo la vida completa del diálogo o la aplicación en todos los estados del equipo. La confirmación final requiere probar el archivo integrado y después observar asignación, apertura, cambio y lectura del ajuste en hardware. [25][32]

El apagado automático es un candidato más pequeño y útil para esa secuencia. Su tabla cambia el último intervalo de 1800 a 3600 segundos; las pruebas verifican las escrituras activa y configurada, la conversión inversa y las unidades nativas de temporizador. Los demás intervalos permanecen iguales en los casos probados. Un valor antiguo de 1800 retenido no se transforma automáticamente en 3600, y la disponibilidad del rótulo no demuestra el tiempo real de apagado. La observación física debe seleccionar de nuevo el intervalo y medirlo. Este caso ofrece una validación funcional clara sin depender de la calidad de una imagen. [26]

### Finding 4 — Hay candidatos concretos de vídeo, pero 1280 × 960 aún representa estiramiento

El cambio de bitrate está vinculado a un literal y a sus consumidores, no solamente a un texto de menú. En la rama nominal estudiada se reemplaza 76000 por 95000 kbit/s. La prueba compara 56 combinaciones del selector con entradas explícitas de formato, región, flags y resultado de una consulta de escena. También sigue el valor al bloque de entrada, al estado del grabador, a una estimación del multiplexor y al bloque de parámetros del codificador. La alternativa nominal de 64000 permanece sin cambio. Esta delimitación permite preparar un experimento específico y evita afirmar que se modificaron todas las calidades o exclusivamente una opción de framerate. [22]

El número 95000 tampoco es el argumento final en el caso 4K ejecutado. Para ancho 3840, la rutina posterior aplica un factor del 96 %: el recorrido stock entrega 72960 y el propuesto 91200 kbit/s al setter de tasa. La estimación previa de vídeo del multiplexor pasa de 9.500.000 a 11.875.000 bytes por segundo, coherente con su división por ocho y cambio de unidad. El probe captura la llamada al setter; no ejecuta todo el control de tasa, el codificador, la escritura en tarjeta o sus decisiones ante presión de buffers. Por eso 91,2 Mbit/s describe un argumento observado en emulación, no el bitrate de un archivo grabado. [22]

Un clip stock medido alrededor de 74,7 Mbit/s aporta una referencia empírica acotada. No convierte 76000 o 72960 en una promesa sobre la media de cualquier escena: la señal, el contenido temporal y el comportamiento del codificador influyen en la comparación que todavía falta. El candidato no cambia por sí mismo el tamaño de los buffers, los límites térmicos ni la capacidad sostenida de la tarjeta. La siguiente validación útil sería un clip breve stock y otro del candidato, con condiciones comparables, análisis de tasas por intervalo y decodificación sin errores. Ningún clip del nuevo candidato está medido aquí. [22][34]

El candidato de duración actúa sobre otro selector. Sustituye el valor por defecto de 1740 por 3600 segundos y conserva la tabla especial que maneja otras opciones HS. Treinta estados de selector y trece límites de entrada por estado, en ambas imágenes, producen 780 comprobaciones del consumidor que toma el mínimo entre la estimación disponible y el cap seleccionado. El código HS 12 comparte el valor por defecto y también cambia; no sería correcto afirmar que todos los caminos HS quedan iguales. El resultado es una ampliación de ese cap local. No se ejecutó la ruta completa de parada ni se modificaron los límites de 4 GB o temperatura. [23]

La documentación Nikon mantiene independientes límites de archivo, duración y condiciones de grabación. Ese contexto refuerza una consecuencia técnica: observar 3600 en el selector no demuestra una hora de vídeo continuo, y dejarlo escrito como «desbloqueo de grabación» adelantaría una conclusión que los consumidores restantes pueden impedir. El mismo criterio excluyó dos falsos positivos: un literal 1799 pertenecía a una conversión numérica y otro 1740 era un desplazamiento de pila. Buscar constantes abrió pistas; seguir sus operandos y usos permitió descartar las que no eran temporizadores. [13][23]

La propuesta geométrica sí tiene un archivo privado reproducido y ejecutado por su probe. En formato interno 5 se reemplaza el preset 63 por el 203; este último, originalmente de 1440 × 1440, se redefine a 1280 × 960. Se propagan las nuevas dimensiones al estado del grabador, al descriptor de cuadro y a cuatro entradas de layout. El código de tasa stock se mantiene en 1 y su conversión en 2997. Las siete selecciones normales ensayadas conservan su geometría salvo la selección 2. No se han enumerado todos los posibles usuarios internos del preset 203, por lo que su reutilización sigue siendo una limitación material. [24]

La diferencia decisiva aparece al seguir la fuente: en modo 23 y flag 1, la entrada sigue siendo 1280 × 720 y el destino pasa a 1280 × 960. El experimento estira verticalmente el material disponible; no añade escena vertical. Los otros modos y flags ensayados pueden seleccionar una ventana fuente de 540 líneas. Las dieciséis combinaciones originales/propuestas pasan el prefijo nativo de límites geométricos con los registros y punteros sintéticos declarados. No se emuló toda la programación del escalador, no se midió la capacidad real del pool de píxeles y no existe todavía un archivo de vídeo resultante que confirme estabilidad, proporciones o marcas de tiempo. [24]

La medición previa de campo de visión muestra por qué ese matiz importa al objetivo del proyecto. En los pares comparables analizados, 720p retenía aproximadamente el 97 % horizontal y el 73 % vertical respecto de la foto 4:3; el camino stock 640 × 480 retenía alrededor del 96 % en ambas direcciones. Son resultados del encuadre y método de esos pares, no un mapa de registros de lectura del sensor. Escalar aquel camino VGA produciría dimensiones mayores sin establecer resolución óptica adicional, y la propuesta actual que parte de 720 tampoco resuelve la cobertura 4:3 buscada. [30]

Para cerrar la brecha se preparó un observador original de geometría: copia diez halfwords nombrados del descriptor que el constructor nativo entrega al validador y agrega el modo activo. Sus 164 bytes de código preservaron registros, CPSR y descriptor en dieciséis casos de emulación; las escrituras quedaron dentro de 26 bytes de un registro propio de 32. Aún necesita asignaciones verificadas de código y RAM para convertirse en un parche instalable y una vista de consulta. Su utilidad es obtener la geometría real del camino activo antes de modificar la ventana de entrada. Tampoco ese diagnóstico, sin pares físicos, demostraría por sí solo el campo de visión del sensor. [24][33]

## Synthesis & Insights

Los resultados más productivos aparecen cuando se conecta una propuesta con su consumidor concreto. El literal de tasa se siguió hasta el argumento del codificador; el código compacto se siguió hasta setter, getter e índices; la palabra Fn se siguió hasta un handle gráfico; una dirección alta se siguió hasta el programa reubicado que realmente la ocupa. Esa conexión produjo candidatos comprobables y también descartó interpretaciones equivocadas. La observación física mínima sigue siendo más estrecha que la amplitud del nuevo conjunto de herramientas. [12][17][20][22][25]

Las correcciones de exposición y pantalla muestran que avanzar también implica retirar candidatos o argumentos anteriores. Conservar la regresión flash y el control negativo `MOVW` hace que esos errores sean reproducibles. Recuperar los nombres LCD/EVF evita que una matriz de salida se use como una afirmación sobre el imager. La base gana capacidad cuando registra qué supuesto dejó de estar respaldado y con qué prueba fue reemplazado, sin borrar los artefactos históricos. [17][18][21]

La siguiente tabla resume el estado de capacidades, sin equiparar cantidades calculadas con resultados de captura. Cada fila remite a su prueba específica. [12][17][22][23][24][26][27][32]

| Componente | Cambio observado o propuesto | Estado de validación |
| --- | --- | --- |
| Remapeo USB | +1666 solicita el código existente de +2000 | Una B700; lectura verificada y retorno de ajuste a cero |
| Exposición ordinaria | Extremos ±2333, índices y widget coordinados | Núcleo corregido emulado; exposición física pendiente |
| AEB | Tercera separación ±1.3 o ±2.0 | Cálculo y recursos locales; capturas pendientes |
| Apagado | Último intervalo de 60 minutos | Conversiones nativas; medición real pendiente |
| Tasa 4K | 95000 nominal; 91200 en el handoff probado | Archivo grabado pendiente |
| Duración | Cap por defecto de 3600 segundos | Parada completa y límites restantes pendientes |
| Vídeo 1280 × 960 | Destino mayor con fuente 1280 × 720 | Diagnóstico de estiramiento; open gate no logrado |
| Nuevo acceso Fn | Índice 9, frame 22 y AEB | Integración completa y hardware pendientes |

Como conclusión de ingeniería, esta base ya permite construir y comparar hipótesis de función, interfaz y formato con bastante más precisión que un parche de etiqueta. Su madurez debe medirse por recorridos completos y resultados de captura añadidos, no por la cantidad de componentes combinados en una sola imagen. Ese criterio conserva el objetivo de nuevas funciones y define qué observación permitiría declarar cada una terminada. [19][24][29][32]

## Limitations & Caveats

La evidencia física B700 proviene de una sola unidad y de una sola modificación funcional verificada. No hay una serie independiente de cámaras, una tasa de fallos observada ni un procedimiento validado que recupere un equipo sin arranque. Por ello no se asigna un porcentaje de brick ni se interpreta la falta de fallos de esa prueba como seguridad del conjunto. El riesgo material de perder el equipo permanece fuera de lo que pueden cuantificar estos datos. [11][12]

La mayor parte de las nuevas afirmaciones depende de la misma imagen oficial y de los probes de este proyecto. Repetir una función con distintos valores aporta cobertura interna; no agrega independencia de dispositivo, autor o implementación. La exigencia ideal de tres fuentes independientes por hallazgo no se cumple para los efectos nuevos en B700. Las referencias de Nikon, Arm, las herramientas y P610 corroboran contratos o métodos diferentes, pero no reproducen estos candidatos. Esta carencia se mantiene explícita en el registro de fuentes y afirmaciones. [3][4][5][14][17][22]

Los estados sintéticos y stubs están declarados por experimento. En vídeo se suministran el resultado de una consulta de capacidad, el valor de un registro de estado y punteros de objetos; el capturador pasivo usa direcciones de código y almacenamiento asignadas solo en el emulador. Las pruebas completas de exposición no usan stubs de llamadas en los caminos indicados, pero tampoco ejecutan por ello el sistema operativo, el guardado de ajustes o toda la cadena sensor/ISP. El programa de la B700 principal no se identifica físicamente como ARM926 por haber pasado un modelo de ese nombre. [17][22][24][33]

Hay ajustes retenidos cuya migración no está implementada y contextos alternativos todavía no enlazados de extremo a extremo. Un valor compacto ±20 guardado antes del candidato de extremos, un intervalo previo de 1800 segundos o un cambio que otra tabla de commit sobrescribe pueden dar resultados diferentes de la selección recién realizada en el estado de laboratorio. Esas condiciones deben resolverse o formar parte de un protocolo de ensayo declarado; no desaparecen porque el archivo tenga su hash previsto. [17][26][29]

Este informe tiene un corte documental. La rama pública identificada y el árbol de trabajo posterior no son el mismo estado publicado; las referencias relativas identifican archivos revisados localmente. La integración Fn, nuevos perfiles y pruebas generales pueden avanzar después de este corte. Antes de publicar un resultado actualizado, corresponde volver a vincular cada afirmación con el archivo y hash efectivamente revisados. [25][28][29][32]

## Recommendations

Primero conviene estabilizar la base compatible con las formas de instrucciones stock y conservar sus regresiones como pruebas obligatorias. El núcleo `481fde4c…` debe reemplazar en los perfiles nuevos a las variantes que afectan la conversión flash o usan `MOVW`. La coordinación de textos debe comprobarse sobre las secciones expandidas del archivo combinado real, manteniendo explícitos los contextos de commit y los ajustes retenidos que aún requieren trabajo. Esta recomendación deriva de los dos fallos reproducidos, no de una preferencia estética de implementación. [17][18][19][29]

El siguiente cierre funcional atractivo es el acceso Fn AEB: completar filas de asignación y opciones, verificar estados habilitados y deshabilitados, aplicar cada opción y leerla de vuelta desde el archivo integrado. La palabra gráfica debe permanecer identificada como bitmap; el icono Fn existente permite resolver esa parte sin introducir recursos nuevos. Una prueba física posterior debe comprobar ambos botones y los modos permitidos, con AEB stock antes de sumar las separaciones ampliadas. Las pruebas de ruta actuales hacen que ese cierre sea concreto, pero no lo declaran realizado. [25][27][32]

En vídeo conviene mantener candidatos separados para tasa, duración y geometría. La tasa puede contrastarse con clips cortos y análisis temporal; el cap necesita primero un recorrido de parada completo y después pruebas que distingan duración, tamaño y temperatura. El candidato 1280 × 960 debe conservar un nombre que indique «solo codificación» o «estiramiento», para que su eventual archivo válido no se confunda con una mejora de cobertura. La capacidad real del pool y los usuarios del preset 203 necesitan revisión antes de combinarlo con otros cambios de carga. [22][23][24]

Para el objetivo open gate, el siguiente dato de mayor valor es la geometría del camino activo y su relación con un par foto/vídeo comparable. El observador propuesto ofrece una forma acotada de obtener parte de ese dato; todavía hay que demostrar dónde alojarlo y cómo mostrar su registro. A partir de esa observación se podrá decidir qué productor de ventana o configuración de entrada merece un experimento coordinado. Reescribir dimensiones sin ese enlace repetiría el estiramiento ya identificado. [21][24][30][33]

La publicación debe conservar los scripts, diarios, resultados estructurados y fallos reproducibles, con la obtención del original a través de Nikon. Una versión pública tiene que describir qué fue instalado, qué se ejecutó localmente y qué no fue medido, y vincular esas distinciones con hashes concretos. Es el modo de hacer revisables los avances sin atribuir a la base funciones de captura todavía pendientes. [1][12][29]

## Bibliography

[1] Nikon (s.f.). "COOLPIX B700 Firmware, V1.6". Página oficial de descarga y cambios. [Fuente primaria](https://downloadcenter.nikonimglib.com/en/download/fw/440.html). Consulta: 2026-12-31.

[2] Nikon (s.f.). "COOLPIX B700: manuals index". Índice oficial de documentación. [Fuente primaria](https://downloadcenter.nikonimglib.com/en/products/333/COOLPIX_B700.html). Consulta: 2026-12-31.

[3] Proyecto Nikon COOLPIX P610 firmware tools (2026). "README: NativeDNG and AF". Publicación original del autor; otro modelo y una unidad. [Repositorio primario](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools). Consulta: 2026-12-31.

[4] Proyecto Nikon COOLPIX P610 firmware tools (2026). "NativeDNG + AF — test results". Registro original de resultados. [Validación primaria](https://github.com/bradleyjnorman-glitch/nikon-coolpix-p610-firmware-tools/blob/main/native-dng-af/VALIDATION.md). Consulta: 2026-12-31.

[5] Unicorn Engine (s.f.). "Programming with C & Python languages". Tutorial original del emulador. [Documentación primaria](https://www.unicorn-engine.org/docs/tutorial.html). Consulta: 2026-12-31.

[6] Capstone Engine (s.f.). "Programming with Python language". Tutorial original del desensamblador. [Documentación primaria](https://www.capstone-engine.org/lang_python.html). Consulta: 2026-12-31.

[7] libgphoto2 (s.f.). "PTP2 camera driver: library.c". Implementación original del controlador. [Código primario](https://raw.githubusercontent.com/gphoto/libgphoto2/master/camlibs/ptp2/library.c). Consulta: 2026-12-31.

[8] Microsoft (s.f.). "WPD_COMMAND_MTP_EXT_EXECUTE_COMMAND_WITH_DATA_TO_WRITE". Contrato WPD del comando con fase de datos. [Documentación primaria](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/wpd-command-mtp-ext-execute-command-with-data-to-write). Consulta: 2026-12-31.

[9] Microsoft (s.f.). "WPD_COMMAND_MTP_EXT_END_DATA_TRANSFER". Finalización de transferencia y respuesta. [Documentación primaria](https://learn.microsoft.com/en-us/windows/win32/wpd_sdk/wpd-command-mtp-ext-end-data-transfer). Consulta: 2026-12-31.

[10] Keystone Engine (s.f.). "Keystone assembler framework". Proyecto original del ensamblador, usado como referencia de herramientas. [Código primario](https://github.com/keystone-engine/keystone/blob/master/README.md). Consulta: 2026-12-31.

[11] Laboratorio B700 (2026). "ptp_remap_stock_baseline.json". Resultado primario de una B700 con firmware oficial. [Evidencia](../evidence/ptp_remap_stock_baseline.json).

[12] Laboratorio B700 (2026). "ptp_remap_postflash.json". Resultado primario de la misma B700 después del candidato individual. [Evidencia](../evidence/ptp_remap_postflash.json).

[13] Nikon (s.f.). "COOLPIX B700 Reference Manual, English 06". Páginas PDF 110, 154, 164 y 165; copia local del manual contrastada con el índice oficial. [Manual primario](https://download.nikonimglib.com/archive3/f2Bcf00K5wyt03AIe7t26d88ZM52/B700RM_%28En%2906.pdf). Consulta: 2026-12-31.

[14] Arm (s.f.). "Procedure Call Standard for the Arm Architecture: AAPCS32". Especificación original de la ABI. [Fuente primaria](https://github.com/ARM-software/abi-aa/blob/main/aapcs32/aapcs32.rst). Consulta: 2026-12-31.

[15] Arm (s.f.). "About the ARM architectures". Relación de ARM926EJ-S y ARMv5TEJ. [Documentación primaria](https://support.arm.com/documentation/dui0471/i/key-features-of-arm-architecture-versions/about-the-arm-architectures). Consulta: 2026-12-31.

[16] Ghidra Project (s.f.). "Headless Analyzer README". Documentación original de procesamiento sin interfaz. [Fuente primaria](https://github.com/NationalSecurityAgency/ghidra/blob/master/Ghidra/RuntimeScripts/support/analyzeHeadlessREADME.md). Consulta: 2026-12-31.

[17] Laboratorio B700 (2026). "exposure_core23_armv5_lab.json". Núcleo preferido, control negativo `MOVW` y modelo ARM926 explícito. [Resultados primarios](../evidence/exposure_core23_armv5_lab.json); [auditoría de construcción](../evidence/exposure_core23_armv5_build_lab.json).

[18] Laboratorio B700 (2026). "exposure_core23_lab.json". Aislamiento de compensación ordinaria y regresión histórica de flash. [Resultados primarios](../evidence/exposure_core23_lab.json); [prueba exhaustiva de la familia histórica](../evidence/exposure_symmetric23_lab.json).

[19] Laboratorio B700 (2026). "nikon_exposure_v1_runtime_probe.json". Recursos y widget nativos sobre un archivo combinado concreto; sus pruebas de texto no actualizan el núcleo histórico incluido. [Resultados primarios](../evidence/nikon_exposure_v1_runtime_probe.json).

[20] Laboratorio B700 (2026). "menu_mods_runtime_sections.json". Descriptores, tamaños y hashes de `.data` y `.prog`. [Resultados primarios](../evidence/menu_mods_runtime_sections.json); [extractor](../analysis/runtime_sections.py).

[21] Laboratorio B700 (2026). "video_runtime_context_lab.json". Inicialización ejecutada de los contextos LCD y EVF. [Resultados primarios](../evidence/video_runtime_context_lab.json).

[22] Laboratorio B700 (2026). "video_bitrate_lab.json". Selector de tasa, transferencias y argumento al codificador. [Resultados primarios](../evidence/video_bitrate_lab.json).

[23] Laboratorio B700 (2026). "video_record_limit_lab.json". Selector de duración y consumidor de mínimo. [Resultados primarios](../evidence/video_record_limit_lab.json).

[24] Laboratorio B700 (2026). "video_geometry_960_lab.json". Ejecución del candidato de geometría, layouts y ventana fuente. [Resultados primarios](../evidence/video_geometry_960_lab.json).

[25] Laboratorio B700 (2026). "fn_aeb_action_key_lab.json". La palabra gráfica Fn es un bitmap; recurso genérico y definición AEB. [Resultados primarios](../evidence/fn_aeb_action_key_lab.json).

[26] Laboratorio B700 (2026). "menu_mods_autooff_lab.json". Tabla, getter, escrituras y conversión de apagado. [Resultados primarios](../evidence/menu_mods_autooff_lab.json).

[27] Laboratorio B700 (2026). "exposure_aeb_spacing_lab.py". Ejecución del comando original para los dos candidatos de separación. [Código primario](../analysis/exposure_aeb_spacing_lab.py); [resultados ±1.3](../evidence/exposure_aeb13_lab.json); [resultados ±2.0](../evidence/exposure_aeb20_lab.json).

[28] Laboratorio B700 (2026). "function_atlas_summary.json". Inventario parcial de hipótesis de función y roles revisados. [Resultados primarios](../evidence/function_atlas_summary.json).

[29] Laboratorio B700 (2026). "modpack.py y runtime_mods.py". Implementación original de composición, conflictos y auditorías. [Generador](../b700poc/modpack.py); [repaquetado de RAM](../b700poc/runtime_mods.py). Estado de integración: árbol de trabajo posterior a `269b7ef`.

[30] Laboratorio B700 (2026). "VIDEO_OPEN_GATE.md". Mediciones previas de encuadre y corrección del papel LCD/EVF. [Análisis y referencias a mediciones primarias](VIDEO_OPEN_GATE.md).

[31] Laboratorio B700 (2026). "video_camera_dictionary_lab.json". Diccionario SXC y límites del contrato inferible. [Resultados primarios](../evidence/video_camera_dictionary_lab.json).

[32] Laboratorio B700 (2026). "menu_mods_fn_routing_lab.json". Rutas propuestas de índice, frame y aplicación AEB; integración en curso. [Resultados primarios](../evidence/menu_mods_fn_routing_lab.json).

[33] Laboratorio B700 (2026). "video_signal_snapshot_lab.json". Observador original de geometría, conservación de registros y límites de escritura. [Resultados primarios](../evidence/video_signal_snapshot_lab.json).

[34] Laboratorio B700 (2026). "observations.json". Observaciones históricas y referencia cuantitativa de un clip stock 4K. [Resultados primarios](../evidence/observations.json).

## Methodology Appendix

La revisión combinó documentación primaria, lectura de artefactos locales, inspección de instrucciones y ejecución acotada de código original. Capstone se usó para revisar operandos y destinos; Unicorn permite fijar arquitectura, memoria, registros y límites de ejecución. Solo el nuevo control de exposición citado como ARM926 emplea el modelo explícito señalado en su evidencia; el nombre de una arquitectura o modo general de emulación no prueba por sí mismo la identidad de un procesador físico. Keystone se conserva como referencia de ensamblado, pero aceptar un mnemónico no sustituye la auditoría de la instrucción emitida ni el control negativo. [5][6][10][17]

Las verificaciones de ABI se apoyan en la especificación Arm para interpretar registros y llamadas, y se completan con la liveness concreta de cada tramo. Una sustitución dentro de una función puede necesitar conservar valores adicionales a los que exige una interfaz pública. Por eso las pruebas de exposición incluyen prólogos, epílogos y rutas inversas, y el observador de vídeo compara también CPSR y el descriptor antes del handoff. La ABI es una referencia de contrato; los efectos específicos proceden de las ejecuciones citadas. [14][17][18][33]

El registro de investigación conserva identidades estables de fuentes, evidencia con localizadores y un ledger de afirmaciones. Para los resultados del proyecto se registran archivos relativos y hashes de sus instantáneas; no se agregan binarios Nikon, fotos, números de serie ni rutas personales. Las citas relativas remiten a los archivos del repositorio revisado. Los documentos HTML y PDF son derivados del Markdown, que constituye la versión principal. La publicación de un árbol posterior requiere que esos enlaces relativos acompañen a las fuentes efectivamente publicadas.

Se revisaron cuatro posibles fallos de interpretación: confundir lectura USB con exposición física, confundir un recurso encontrado en flash con el widget ordinario, confundir un contexto de salida LCD/EVF con lectura del sensor y confundir dimensiones codificadas con mayor campo de visión. Las correspondientes correcciones se conservaron en vez de ocultarlas. Los resultados stock, las variantes históricas y los candidatos actuales se mantienen diferenciados por sus identidades. [11][12][17][18][19][21][24]

La triangulación es desigual por diseño de los datos disponibles. Nikon respalda la referencia stock; Arm, los contratos de arquitectura y ABI; los proyectos de herramientas, sus APIs; P610, un antecedente experimental sobre otro modelo. Los efectos nuevos B700 tienen una sola procedencia de firmware y, cuando hay hardware, una sola unidad. El ledger no cuenta los múltiples probes de esa procedencia como autores o cámaras independientes. Las inferencias y recomendaciones se identifican como tales, y no reciben un grado de validación física que no existe. [1][3][4][14][15][17][22]

Los controles de calidad previstos son revisión de citas y enlaces, comprobación de estructura y extensión, validación de afirmaciones contra la evidencia guardada y extracción del texto del PDF para detectar pérdidas en la exportación. Una verificación de acceso web acredita que un enlace responde; no decide si respalda el contenido técnico. Las referencias locales requieren comprobación de archivo y hash en lugar de una petición HTTP. Esa diferencia debe acompañar al resultado de los validadores, especialmente mientras la nueva integración no se publique.

### Counterevidence Register

| Interpretación retirada o limitada | Observación que obliga a corregirla | Resultado de la revisión |
| --- | --- | --- |
| El setter leído implica más exposición física | El resultado USB no incluye medición de capturas. [12] | Solo se afirma el cambio de control |
| La conversión inversa anterior era exclusiva de exposición ordinaria | Los códigos flash ±20 cambiaban al índice central. [18] | El núcleo nuevo conserva el cuerpo compartido |
| El ensamblado previo bastaba para ARM926 | El getter `MOVW` falla el control negativo explícito. [17] | Se adopta el literal mediante `LDR` |
| Las matrices de contexto describían el sensor | La inicialización registra dispositivos LCD y EVF nombrados. [21] | Se corrige su papel de salida |
| La palabra intermedia Fn seleccionaba una acción | El renderizador la transforma en handle de bitmap. [25] | Se separa gráfico de dispatch |
| 1280 × 960 implicaba más altura de escena | La fuente del caso ejecutado sigue en 1280 × 720. [24] | Se identifica como estiramiento |

### Claims-Evidence Table

| Afirmación principal | Soporte primario | Independencia y límite |
| --- | --- | --- |
| El parche individual cambia la lectura solicitada | Registros stock y postflash. [11][12] | Una unidad, sin exposición medida |
| Las secciones de RAM y recursos fueron reconstruidos | Descriptores, hashes y funciones nativas. [19][20] | Una imagen, sin lectura del estado vivo |
| El núcleo corregido supera el modelo ARM926 indicado | Llamadas completas y control negativo. [17] | Compatibilidad local; CPU física sin identificar |
| El nuevo argumento de tasa llega a 91200 en el caso probado | Selector y tramos hasta el setter. [22] | Sin clip del candidato ni codificador completo |
| La propuesta 960 no logra open gate | Dimensiones fuente/destino y layouts. [24] | Sin captura del candidato ni pool real medido |

El ledger de afirmaciones conserva soporte y localizadores más detallados que esta tabla. Las validaciones automáticas se acompañan de revisión de alcance: una coincidencia de términos o números entre una afirmación y un resultado no basta para atribuir al hardware un efecto que el resultado declara sin verificar.
