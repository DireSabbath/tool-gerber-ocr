> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Exportación OCR de designadores de serigrafía Gerber

Ventana de programa independiente (no un navegador): tras importar un Gerber RS-274X, primero verifica la orientación de la placa y marca las capas, luego selecciona con un rectángulo las almohadillas idénticas para extraer coordenadas, elimina los paneles sobrantes y deja solo uno, abre «Corrección en vivo del OCR de designadores» para reconocer los designadores de serigrafía y por último exporta. Barra de capas a la izquierda, barra de coordenadas a la derecha; el ancho de ambas columnas se ajusta al contenido al cargar, y el lienzo de vista previa hace zoom y desplazamiento como Yuhua GerView.

1. **Archivo → Abrir archivo** (RS-274X / `.gbx`, incluidos `to`/`ts` sin extensión), confirma la cara superior/inferior y marca las capas necesarias
2. En la capa de almohadillas/pasta de soldadura, **selecciona con un rectángulo las almohadillas idénticas** para extraer coordenadas; tras seleccionar una región, usa el menú contextual **Conservar solo el panel seleccionado** para quitar los demás paneles
3. **Archivo → OCR de designadores** abre «Corrección en vivo del OCR de designadores»: marca **Etiquetado automático** para escanear la serigrafía (C63, U11…) y fijarla a los componentes; sin marcar solo se muestran los gráficos y escribes el designador tras hacer clic. F1/F2 anterior/siguiente
4. **Archivo → Exportar** CSV, Excel, PDF del dibujo de designadores

Las placas de ejemplo (`111/`, `DS2L02196A/`, `灯板.gbx`) no están en el árbol de Git; consulta `business-gerber-data.zip` en «Recursos de referencia / archivos grandes» más abajo. Tras descomprimirlo en la raíz del repositorio, la ventana carga `DS2L02196A` automáticamente al arrancar.

## Alcance

Solo cuatro pasos: importar el Gerber RS-274X y confirmar orientación/capas → seleccionar almohadillas, extraer coordenadas y dejar un único panel → corrección en vivo del OCR de designadores (el etiquetado automático se puede activar o desactivar) → exportar CSV / Excel / PDF del dibujo de designadores.

No incluye programación SMT, MES, bibliotecas de componentes, alimentadores, enseñanza de máquina, operaciones de capa Yamaha/ODB/DXF/taladrado/lista de red/CAM, ni una interfaz web.

## Instalación

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Ventana de programa independiente

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

El título de la ventana es `Gerber 位号识别`: lienzo Gerber negro, almohadillas magenta, serigrafía blanca, cruz blanca a pantalla completa (punto rojo en la intersección), HUD en la esquina superior izquierda (coordenadas/zoom/**positivo negativo**/**capa de coordenadas**). La barra de menús superior es **Archivo / Ver / Capa / Editar / OCR de designadores**. El menú Archivo contiene Abrir archivo / Limpiar capas / OCR de designadores / Exportar / Al portapapeles. **Abrir archivo** muestra «Importar archivo» (Gerber RS-274X, se pueden elegir varias capas); tras importar solo se cargan las capas, no se extraen coordenadas y el OCR no se ejecuta automáticamente. Usa primero la vista para confirmar la cara superior/inferior y marca a la izquierda la capa de almohadillas o de pasta de soldadura; con el botón derecho en una capa puedes hacer **positivo/negativo de una capa, rotar, reflejar, desplazar**. Tras seleccionar almohadillas idénticas con un rectángulo, haz clic derecho en **Extraer coordenadas de las almohadillas seleccionadas**, o usa el menú Editar **Seleccionar almohadillas idénticas** / **Placa LED redonda** / **Extraer coordenadas de almohadillas idénticas a 45° 1/2** / **Rotar capa 90°** / **Aplicar coordenadas del centro de almohadilla a componentes idénticos**. **Seleccionar almohadillas idénticas** amplía el resaltado por tamaño (W/H) y no trata todo el rectángulo como un único encapsulado, lo que perdería la mayoría de las almohadillas; **Placa LED redonda** extrae con un clic los LED de todos los ángulos como hace Yuhua (ángulo diagonal 2); el menú Capa y el clic derecho permiten **Rotar 90°**. Cuando hay coordenadas puedes usar el clic derecho **Eliminar componentes seleccionados**, **Conservar solo el panel seleccionado**, **Recortar capas**, **Combinar paneles en una placa**. El origen es la esquina inferior izquierda del AABB de las almohadillas seleccionadas. **Archivo → OCR de designadores** abre «Corrección en vivo del OCR de designadores»: el etiquetado automático está marcado por defecto y RapidOCR escanea la serigrafía y la fija a los componentes; sin marcar solo se muestran los gráficos y, tras hacer clic en un componente, escribes en el cuadro «Designador». F1/F2 cambian al anterior/siguiente. Los resultados se escriben en la barra de coordenadas a la derecha de la ventana (Designador / X(mm) / Y(mm) / Rotación / Capa), con la barra de capas a la izquierda; el ancho de ambas columnas se mide a partir de los encabezados y del contenido de las celdas al inicializar, y las barras laterales izquierda y derecha se expanden hasta que el texto se ve completo (las columnas se pueden arrastrar después). La barra inferior distribuye coordenadas relativas / zoom / nombre de capa / estado según el ancho de la ventana, se acorta cuando es demasiado larga y muestra el texto completo en una ayuda emergente, de modo que nunca se solapan. **Limpiar capas** descarga el Gerber, las coordenadas y la vista previa, y el lienzo vuelve a quedar en blanco (no queda la imagen base importada). El zoom y el desplazamiento del lienzo siguen a Yuhua GerView pcbImagePanel: la rueda transforma de inmediato el último fotograma vectorial 1:1, el arrastre con el botón derecho desplaza ese fotograma, la intersección de la cruz es un punto rojo; los recuadros de componentes siempre se superponen en coordenadas de mundo; el redibujado vectorial con antialiasing se hace cuando está inactivo. La exportación pregunta primero la cara (superior T / inferior B) y escribe CSV / Excel / PDF del dibujo de designadores.

Este programa solo tiene la ventana de escritorio, sin modo por lotes de línea de comandos para el usuario. `python -m gerber_ocr` simplemente abre la ventana.

## Convenciones de nombres de capa

| Función | Indicios de reconocimiento |
|------|----------|
| Serigrafía | `SY`, `silk`, `gto`, `to`, `.gts` trazos de máscara de soldadura (cuando no hay overlay) |
| Coordenadas de pasta de soldadura | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Almohadillas/cobre | `TP`, `.gtl` / `.gbl` |

## Pruebas

```bash
python -m pytest tests -q
```

Si no se han descargado los Gerber de negocio, los casos que dependen de `111/`, `DS2L02196A/`, `灯板.gbx` se **omiten** (no hacen fallar CI) y el motivo de la omisión incluye el comando de descarga. Para ejecutar las pruebas completas a nivel de placa en local:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## Cómo grabar una demostración

1. Tras instalar las dependencias, inicia la ventana de escritorio en la raíz del repositorio:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   Si los ejemplos ya están descomprimidos, `DS2L02196A` se carga automáticamente (si esa carpeta no existe, pulsa «Abrir» y elige un Gerber).
2. Empieza a grabar la pantalla (Windows: Win+G u OBS; macOS: Cmd+Shift+5; Linux: OBS / `ffmpeg -f x11grab`). Basta con grabar la ventana del programa.
3. Opera en este orden:
   - Mueve el ratón sobre el lienzo negro para mostrar la cruz de pantalla completa y las coordenadas y el zoom en vivo arriba a la izquierda; la rueda amplía de inmediato el último fotograma vectorial (no un PNG escalonado).
   - Tras importar el Gerber, confirma la orientación de la placa, marca la capa de almohadillas, selecciona almohadillas con un rectángulo para extraer coordenadas; si hace falta, conserva solo el panel seleccionado.
   - Abre **Archivo → OCR de designadores**, marca el etiquetado automático y en la barra de coordenadas de la derecha aparecen designadores como C63 y U11.
   - Pulsa **Archivo → Exportar**, elige la cara `T`, confirma y selecciona una carpeta vacía para generar CSV / Excel / PDF del dibujo de designadores.
   - (Opcional) Pulsa **Ver → Negativo** / **Positivo** para cambiar la polaridad y luego **Archivo → Abrir archivo** para cargar otro conjunto de ejemplos.
4. Detén la grabación. Unos 45–90 segundos bastan para que el flujo se entienda.

## Recursos de referencia / archivos grandes

Los siguientes elementos se han sacado del árbol de Git y se han movido a la prepublicación privada [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) (**no** sobrescribas la etiqueta existente `windows-portable`). El antiguo `yuhua-ref` se ha fusionado en esa release como `yuhua-smt-install.zip`. Las pruebas y CI **no necesitan** estos archivos; que falten no es un fallo del producto.

| Ruta original | Recurso de la release | Descripción |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | Instalador de MES de referencia (unos 41MB de exe + desinstalador). **Solo para comparación in situ, no es un producto.** No incluyas instaladores crackeados o de terceros en el paquete portátil ni en otras releases del producto. |
| Antiguo `yuhua-ref` | `yuhua-smt-install.zip` | Instalador de Yuhua SMT fast programming system / GerView (referencia de disposición y de la cadena Gerber). **No es un producto, no lo incluyas en el paquete portátil.** Contiene configuración SQL; no confirmes el ini en Git. |
| Interfaz extraída del instalador | `yuhua-ui.zip` | Ventana de GerView, reglas, iconos de la barra de herramientas, colores de la capa de coordenadas. **No es un producto, no lo incluyas en el paquete portátil.** No contiene el ini SQL. Usa esto para igualar el estilo; no hace falta descomprimir el instalador completo. |
| `demo.mp4` | `demo.mp4` | Grabación de demostración (unos 12.5MB) |
| `video/` (28 `.mp4`, antes en Git LFS) | `video.zip` | Colección de vídeos de demostración de referencia (unos 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Datos Gerber de negocio (un zip; descomprímelo de nuevo en la raíz del repositorio) |

Descarga (requiere acceso de lectura a este repositorio privado):

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

Al descomprimir `smt-mes.zip` se obtiene `SMT生产管理系统/`; al descomprimir `video.zip` se obtiene `video/*.mp4`; al descomprimir `business-gerber-data.zip` se obtiene `111/`, `DS2L02196A/`, `灯板.gbx`. Estas rutas ya están en `.gitignore`; no las confirmes otra vez. El manifiesto y el SHA256 están en `MANIFEST.txt` de la misma release.

Esta vez **no se reescribió el historial de Git**: las confirmaciones antiguas aún contienen punteros y objetos LFS. Clonar el `main` actual ya no descarga estos blobs; recuperar la cuota de LFS de GitHub requeriría una limpieza de historial aparte.

## Paquete portátil para Windows (sin instalar Python)

El programa, Python de 64 bits, los modelos OCR y la ventana de dibujo WinForms se empaquetan en una carpeta que se puede copiar a Windows 10/11 y ejecutar con doble clic.

Compila y sobrescribe la prepublicación móvil con un solo comando desde la raíz del repositorio:

```bash
python pack/publish_rolling.py
```

**Cada fusión en `main` publica un paquete nuevo**; solo se ejecuta en el entorno de nube, no mediante GitHub Actions. Un Cloud Agent alojado en Cursor **no ejecuta `sessionStart`**, por lo que `.cursor/hooks.json` compara **`origin/main`** con el commit del paquete móvil actual en **`stop` y `afterAgentResponse`**; cuando main tiene cambios de producto sin publicar, el hook ejecuta `python pack/publish_rolling.py --ref origin/main` en esta misma máquina (tiempo límite de 600 segundos). Las ramas de funcionalidad no fusionadas en main no se empaquetan. Si el mismo commit de main ya se compiló, se omite. Los registros de compilación van a stderr; el hook escribe solo JSON en stdout.

Se obtienen `dist/GerberOCR-windows/` y `dist/GerberOCR-windows.zip`, y se sube a [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) sobrescribiendo el zip del mismo nombre. Solo compilar, sin publicar:

```bash
python pack/build_windows_portable.py
```

En Windows, descomprime y haz doble clic en `GerberOCR.bat`. No separes el directorio `runtime`. No hace falta tener Python, pip ni Tesseract instalados. Basta con descargar `GerberOCR-windows.zip` de la página. Cada compilación correcta sobrescribe el mismo archivo.
