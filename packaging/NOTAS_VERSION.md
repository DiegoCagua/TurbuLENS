## TurbuLENS 1.8.0

Descarga el archivo de tu sistema, descomprímelo y abre TurbuLENS: no hay que instalar nada más. Funciona en **español, inglés y portugués**.

| Sistema | Archivo | Se abre con |
|---|---|---|
| Windows 10/11 (64 bits) | `TurbuLENS-v1.8.0-Windows-x64.zip` | `TurbuLENS.exe` |
| Mac con Apple Silicon (M1, M2, M3, M4…) | `TurbuLENS-v1.8.0-macOS-AppleSilicon.zip` | `TurbuLENS.app` |
| Mac con Intel | `TurbuLENS-v1.8.0-macOS-Intel.zip` | `TurbuLENS.app` |
| Linux (64 bits) | `TurbuLENS-v1.8.0-Linux-x64.tar.gz` | `TurbuLENS` |

### En esta versión
Revisión con los resultados del artículo para eSpectra y del Taller 3.

**Escala de placa medida con las estrellas**
- Nuevo **Medir con un video enfocado…** en Parámetros. Se graban unos 3 s con las estrellas enfocadas, con el mismo montaje del DIMM y antes de poner la máscara; TurbuLENS detecta las estrellas y las compara con un catálogo de 2,55 millones de estrellas (AT-HYG 3.2: Tycho-2 y Gaia DR3) que viene incluido, llevado a la fecha de la grabación con el movimiento propio.
- Da la escala con su incertidumbre (dispersión entre bloques de cuadros), la rotación, si la imagen está espejada y la **focal efectiva**, que dice si había un reductor o una Barlow. Con las imágenes de la cúpula del 16 de octubre da 1,6945 ± 0,0004″/px con 13 estrellas, lo mismo que la astrometría del taller (el CGE Pro 1100 trabajaba a 1801 mm y no a 2800 mm).
- Acepta videos (MOV, MP4, AVI, SER…) e imágenes (FITS, PNG, TIFF, JPG).

**Tiempo de exposición**
- En Parámetros se puede escribir la **exposición de cada cuadro**. Resultados avisa cuando es larga (10 ms o más, o si la corrección de Tokovinin sube el seeing más de un 5 %), con el seeing medido y el corregido.
- Nueva opción **Valor principal del seeing**: medido (como hasta ahora), corregido por exposición o automático (el corregido cuando la exposición es larga). Los dos valores salen siempre en las exportaciones, el historial y el informe.

**Satélite**
- La referencia despejada de T13 es ahora **automática**: en el OAN, 284,8 K (la noche despejada del 15 de octubre); en otro sitio, la hora más despejada de la serie. La noche nublada del 16 de octubre queda nublada en sus seis instantes.
- Si quedan **menos de 5 instantes despejados**, no se calcula el seeing: la recta de tendencia pasaba casi por todos y daba valores imposibles para Bogotá (0,2–1,7″ esa noche).
- Los avisos de nubes, series cortas y pocos instantes salen en un recuadro arriba de la serie, y el resumen dice qué referencia se usó.

Lo que trajo la 1.7.1 (prueba con los archivos reales del Taller 3): medir todas las estrellas con fondo y ruido locales, píxeles calientes y rayos cósmicos ignorados, referencia despejada de T13 y recálculo al momento en el modo satélite.

Lo que trajo la 1.7.0 (revisión completa de la experiencia de uso):

**Cargar el video**
- Página de inicio nueva: una zona amplia para soltar o buscar el video, la lista de **videos recientes** (un clic y se abre) y **consejos para grabar**.
- **Primer vistazo**: al abrir un video, TurbuLENS revisa el primer cuadro y dice si se ve la imagen doble, a qué separación, si la estrella satura la cámara o si se ve débil. La vista previa marca la estrella con un anillo y la muestra ampliada en una esquina.
- `Ctrl+O` (`⌘O` en el Mac) abre un video, o una imagen en el modo imágenes.

**Procesar en vivo**
- Mientras procesa, **Procesar** muestra el recorte que se está midiendo con los dos centroides, el **seeing parcial**, cuántos cuadros lleva, el porcentaje con los dos puntos y una gráfica de la separación en los últimos cuadros.

**Resultados e historial**
- El seeing lleva su **incertidumbre estadística** (por ejemplo 1,74″ ± 0,05): cuánto cambiaría con otro tramo igual de largo del mismo cielo, contando que los cuadros seguidos no son del todo independientes. Sale también en las exportaciones, en el historial y en el informe PDF.
- El **historial** muestra primero la etiqueta, el seeing (con su ±), el seeing corregido por exposición y r₀; se ordena por cualquier columna con un clic en el título y un **doble clic abre** el análisis en Resultados. Antes de reemplazar un análisis sin guardar, pregunta.
- Al borrar del historial el análisis que está abierto, este vuelve a quedar «sin guardar» (antes se podía perder sin aviso). La confirmación dice cuáles se van a borrar.
- Las notas del procesamiento (región ajustada, estrella perdida y reencontrada…) salen en el idioma elegido.

**Para todas las pantallas**
- Las páginas caben en ventanas de 1280 × 720 sin desplazarse de lado: la pantalla de inicio, los parámetros, el visor de píxeles, la calibración, el satélite y las preguntas se acomodan al ancho disponible.
- Modo educativo: las lecciones ya vistas llevan ✓ en el menú (solo durante la sesión).

**Satélite**
- Al elegir la calibración de Λ₀ de Bogotá, el espesor z pasa a 1 km (antes podía quedar en 4 km y el seeing salía menos de la mitad del real). Si cambias Λ₀ o z, la calibración pasa a «Propio».
- Calibrar Λ₀ con el DIMM o quitar el seeing actualiza la carpeta de resultados de esa noche en vez de crear otra.

Lo que trajo la 1.6.2 (revisión con los datos del Taller 3: Altair con el CGE Pro 1100 y la ST-2000XM, darks, flats y GOES-19):

**Calibración de imágenes**
- Respeta `CALSTAT` y el «Auto-Dark Subtraction» de TheSkyX: a una imagen con el dark ya restado no se le resta otro (antes el fondo quedaba negativo). Una casilla permite ignorar la cabecera.
- Suma el `PEDESTAL` de la cabecera al leer.
- Con darks de dos o más exposiciones (el bias cuenta como 0 s) ajusta por píxel el modelo lineal D(t) = B + I·t y construye el dark de cualquier exposición; guarda `bias_del_modelo` y `corriente_oscura`.
- Conserva todos los avisos (también el de temperatura), muestra con qué dark se corrigen los flats y avisa si la carpeta o el nombre sugieren un filtro distinto al de la cabecera.
- Opcional: limpiar píxeles calientes (del modelo de darks) y quitar rayos cósmicos (L.A.Cosmic simplificado, con la ganancia `EGAIN`).

**Visor y estrellas**
- Modelos gaussiana, gaussiana girada y Moffat; el modelo se integra sobre el píxel y avisa si el FWHM es menor que 3 px.
- Corrección al cenit con `CENTALT` o `AIRMASS`.
- Escala de placa desde la cabecera (`XPIXSZ`/`FOCALLEN`) o medida con dos estrellas de separación conocida.
- **Medir todas las estrellas**: descarta saturadas, vecinas y halos, y da el FWHM promedio, su desviación, el histograma y la tabla en CSV.

**Dispositivos**
- Campos de reductor o Barlow y de binning; nuevo «Celestron CGE Pro 1100 + reductor f/6,3» con la focal medida por astrometría (1801 mm).

**Satélite**
- Λ₀ es un parámetro: por defecto la calibración de Bogotá (6,4 × 10⁻¹², z = 1) y un botón para calibrarlo con el seeing del DIMM.
- «Solo el píxel del sitio» usa de verdad un píxel (antes promediaba 3 × 3) y es el cuadro por defecto.
- Acepta archivos con « (1)» en el nombre y lee la hora del propio NetCDF; avisa si un archivo no se puede ubicar en el tiempo.
- Marca los instantes nublados (T13 varios kelvin por debajo de la hora más despejada) y no calcula su seeing.
- Avisa cuando la serie usada dura menos de 2–3 horas.

Lo que trajo la 1.6.1:
- **Seeing corregido por el tiempo de exposición.** Cada cuadro de un video de cámara de fotos o celular dura 1/30 o 1/60 s, y en ese tiempo el viento promedia parte del movimiento de los puntos: el seeing medido sale más bajo que el real. TurbuLENS compara el seeing de los cuadros sueltos con el de parejas de cuadros seguidos y extrapola a exposición cero con la fórmula de Tokovinin (2002), ε₀ = ε₁^1,75 · ε₂^−0,75. El valor sale en Resultados (*Corregido por exposición*, con la correlación r₁ entre cuadros), en las exportaciones, en el historial y en el informe.
- **Dispositivos** ya no tiene la fila de montajes: telescopio, cámara y máscara se eligen por separado.
- El **ancho del video** se explica en la ventana, la calculadora y la ayuda: son los píxeles a lo ancho, el primer número de la resolución (en 1920 × 1080 es 1920).
- Se revisaron los datos de los equipos (tamaño de píxel, ancho del sensor, focales) y la fórmula de la escala: con el Celestron 8SE y la Canon T5i en video Full HD la escala es 1,179″/px, porque la T5i lee todo el ancho del sensor (22,3 mm) y lo reduce a 1920 px.

Lo que trajo la 1.6.0:
- Equipos nuevos del OAN: Celestron CPC 9.25″ y CGE Pro 1100 (11″), SBIG ST-402ME (filtros BVI y espectrógrafo DSS-7) y ST-2000XM.
- **TurbuLENS recuerda el último equipo** que aplicaste, con D, B, λ y la escala, y lo usa al abrir el programa. Con una cámara de fotos, si abres un video de otro tamaño, la escala se recalcula sola con el nuevo ancho. Esto reemplaza a los perfiles.
- El tipo de cámara (**de fotos o celular** / **astronómica**) lo pone la cámara elegida; el ancho del video se toma siempre del video cargado.
- La calculadora de la escala (*Calcular…*) empieza cerrada.
- Las ventanas de ayuda (**!**) se abren junto a su botón y en la misma pantalla, también con varios monitores o con la barra de tareas a un lado.
- Flechas visibles en las listas desplegables y en los campos numéricos, en los dos temas.
- Satélite: si no se puede leer ninguna imagen (sin internet o sin datos para esas horas), lo dice así y no crea una carpeta de resultados vacía; si un canal falla a mitad de la serie, la serie sigue y la tabla indica qué canal faltó.
- Las gráficas guardadas como PNG se proponen en la última carpeta usada.

Lo que trajo la 1.5 (en la 1.5.1 se sumó **José Alejandro López Hernández** como autor):

### Medición del seeing
- El modo de mediciones se llama ahora **Medición del seeing** (antes «Análisis científico»).
- **Exportar en dos pasos**: eliges los formatos y la carpeta de destino y pulsas **Generar**. Los archivos se crean en ese momento; *Ver archivos* abre la carpeta.
- Un análisis se puede **guardar en el historial varias veces** (con otra etiqueta o después de cambiar los parámetros). Si cierras TurbuLENS, abres otro video o procesas de nuevo con un análisis sin guardar, te pregunta si quieres guardarlo.
- Si en el tramo no se detectan los dos puntos de la estrella, las gráficas quedan **vacías** con un aviso que dice qué revisar.
- El informe PDF completo trae los valores y las gráficas; la explicación de cómo leer las correlaciones *r* está en la lección 8 del modo educativo, con los números de tu análisis.
- **Equipos propios**: en *Dispositivos (OAN y propios)* agregas tu telescopio, tu cámara o tu máscara; quedan guardados junto a los del OAN.
- Al lado de D, B y λ se ve el rango de valores permitido.
- Las gráficas leen el valor del punto bajo el cursor; con clic derecho se guardan como PNG o se copian, y con doble clic se ven en grande.

### Satélite
- **Serie de una noche**: elige *Desde* y *Hasta* con imágenes cada 30 o 60 minutos (la serie puede pasar la medianoche).
- **Seeing desde el satélite** con los canales 9, 13 y 16 (método de Cavazzani, Ortolani y Zitelli, 2012): función de estabilidad, su tendencia en la noche y el seeing hora por hora, con gráficas y tabla.
- **Criterio del Sol**: calcula la altura del Sol en cada hora y deja fuera las horas de día o de crepúsculo.
- **Mapa** sobre el recorte: costas, países y departamentos; al pasar el cursor se leen la latitud, la longitud y el valor. El zoom no se aleja más allá del recorte completo.
- **Lectura solo de la zona**: pide al servidor únicamente las partes del archivo que cubren tu recorte (≈2 MB por canal en vez de ≈25 MB).
- Cada evaluación se guarda en su propia subcarpeta, por ejemplo `evaluadas_dia_20261019_18-23_20261126_100953`, con la serie, los valores de cada canal, las gráficas, los recortes y un LEEME con los parámetros.
- Página **Cómo funciona**: el satélite GOES, qué mide cada uno de los 16 canales y el método del seeing con sus fórmulas.
- Recorte mínimo de 10 km.

### Imágenes
- Regiones **rectangulares, circulares o elípticas**.
- **Escala variable** como en DS9: histograma con el negro y el blanco, límites manuales y la opción de usar los mismos límites en todos los cuadros.
- **FWHM y seeing de una estrella**: ajuste de una gaussiana 2D, radio al primer sigma, FWHM en píxeles y, con la escala de placa, en segundos de arco.
- **Gráficas de la imagen**: perfil radial de la estrella, histograma de la región y perfiles horizontal y vertical.
- Calibración: **diagnóstico del flat** (cuánto corrige y si los flats están saturados) y **Comparar antes y después** con los mismos límites de brillo.
- Se pueden arrastrar imágenes y carpetas a la ventana.

### Manual
- Manual nuevo en PDF dentro de cada descarga: uso paso a paso de los cuatro modos, cómo medir con un equipo propio, los fundamentos y el código de las partes principales.

La primera vez, Windows puede mostrar «Windows protegió su PC»: pulsa *Más información → Ejecutar de todas formas*. En Mac, abre la app con clic derecho → *Abrir*.

Cómo citar: Cagua Lozada, D. F., Cruz Ospina, F. E., Pinto Sanabria, S. J., & López Hernández, J. A. (2026). *TurbuLENS* (versión 1.8.0) [Software]. https://github.com/DiegoCagua/TurbuLENS
