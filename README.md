# RawChopper
Turn long, boring raw videos into bite-sized clips ready for social media.

## Features 

### feat1: extracción automática de clips

`feat1` analiza grabaciones de la DJI Osmo Pocket 3 y vídeos de la Insta360 X3 que ya hayan sido convertidos a vídeo plano. Busca cambios visuales candidatos y extrae clips breves sin volver a codificar el vídeo. No monta una secuencia ni añade música: eso queda para feat2 o para un editor de vídeo.

El análisis es heurístico: detecta cambios de imagen/luminosidad y cortes de escena, no reconoce semánticamente curvas, a tu perra ni qué momento es interesante. Vibraciones, movimiento normal de la moto, sombras y exposición automática pueden generar falsos positivos. Los valores iniciales son provisionales y están pensados para probarse y ajustarse con grabaciones reales.

## Estructura

```text
.
├── gallery/
│   ├── video/       # Vídeos fuente: Pocket 3 o Insta360 ya aplanada
│   ├── music/       # Reservada para feat2; feat1 no la usa
│   └── export/      # Una carpeta de resultados por ejecución
├── scripts/
│   └── run-feat1.sh # Atajo para ejecutar desde cualquier directorio
├── src/
│   └── clip_extractor/
├── tests/
├── pyproject.toml
└── README.md
```

Los archivos de vídeo de las carpetas `gallery/` no se incluyen en el control de versiones.

## Requisitos

- Ubuntu 22.04.
- Python 3.10 o posterior.
- `uv`, para crear y mantener el entorno del proyecto.
- `ffmpeg` y `ffprobe`, instalados como utilidades del sistema.
- El paquete Python `scenedetect`, que incluye PySceneDetect y su backend OpenCV.

### Instalar las utilidades en Ubuntu

En la máquina donde se vaya a ejecutar:

```bash
sudo apt update
sudo apt install ffmpeg
ffmpeg -version
ffprobe -version
```

Instala `uv` siguiendo las instrucciones oficiales de Astral. Una opción documentada es:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv --version
```

Si `uv` no queda en el `PATH`, abre una terminal nueva o añade la ubicación indicada por el instalador al `PATH`.

### Crear el entorno e instalar dependencias

Desde la raíz del proyecto:

```bash
uv sync
```

Esto prepara `.venv` y resuelve las dependencias declaradas en `pyproject.toml`. `uv` generará `uv.lock` para registrar la resolución concreta de dependencias en esa máquina.

## Preparar el material

- Copia los vídeos originales de la Pocket 3 a `gallery/video/`.
- Para la Insta360 X3, primero exporta desde el programa de Insta360 un vídeo plano ya encuadrado y en formato 9:16; coloca ese resultado en `gallery/video/`.
- feat1 procesa los archivos de vídeo encontrados recursivamente dentro de las rutas de entrada. Las extensiones reconocidas incluyen MP4, MOV, MKV, M4V, AVI, MTS, M2TS y WebM.
- feat1 conserva la extensión del vídeo fuente y copia sus flujos de vídeo/audio. Un contenedor o códec concreto puede no ser compatible con la combinación de streams de origen; FFmpeg informará del error en lugar de recodificar silenciosamente.

## Ejecutar feat1

Desde la raíz del proyecto, con los valores provisionales:

```bash
uv run feat1
```

También se puede usar el atajo:

```bash
bash scripts/run-feat1.sh
```

De forma predeterminada, procesa `gallery/video/`, escribe resultados en `gallery/export/` y crea una subcarpeta `run-<fecha-y-hora>/` con los clips y `summary.md`. Cada ejecución conserva sus propios resultados.

### Modos de detección

El modo se selecciona con `--mode`:

| Modo | Decisión |
|---|---|
| `opencv` | Solo el análisis visual propio: diferencia entre fotogramas muestreados y variación de luminosidad. |
| `pyscenedetect` | Solo los cortes sugeridos por `ContentDetector` de PySceneDetect. |
| `or` | Propone momentos detectados por cualquiera de los dos métodos. Si ambos sugieren el mismo momento dentro de la tolerancia, los agrupa en un solo candidato. |
| `and` | Solo acepta sugerencias de ambos métodos que coincidan dentro de la tolerancia; el instante combinado es el punto medio entre las dos detecciones. |

El modo predeterminado es `or`, para empezar con más candidatos que revisar. La tolerancia predeterminada es 1 segundo. En los modos individuales no interviene en la selección. PySceneDetect utiliza OpenCV como backend de lectura de vídeo por defecto; por tanto, elegir `pyscenedetect` desactiva el análisis OpenCV propio, no necesariamente el uso interno de OpenCV por PySceneDetect.

### Parámetros principales

| Opción | Valor inicial | Descripción |
|---|---:|---|
| `--clip-duration` | `4` segundos | Duración objetivo del clip; el instante detectado se coloca en su centro y la ventana se ajusta al inicio/final del vídeo. |
| `--cooldown` | `15` segundos | Descanso desde un instante seleccionado antes de aceptar otro candidato del mismo vídeo. Usa `0` para desactivarlo. |
| `--tolerance` | `1` segundo | Desfase máximo entre sugerencias de OpenCV y PySceneDetect para agruparlas en `or` o hacerlas coincidir en `and`. |

La duración efectiva puede diferir de la solicitada: al copiar los flujos sin recodificar, el punto de búsqueda puede ajustarse a un fotograma clave cercano. Los tiempos del resumen son los límites solicitados al extractor, no una medición cuadro a cuadro del archivo resultante.

### Ejemplos

Procesar solo con PySceneDetect, clips de 5 segundos:

```bash
uv run feat1 --mode pyscenedetect --clip-duration 5
```

Exigir coincidencia entre detectores, usando 2 segundos de tolerancia y 20 segundos de descanso:

```bash
uv run feat1 --mode and --tolerance 2 --cooldown 20
```

Procesar un archivo concreto y escribir en otra carpeta:

```bash
uv run feat1 \
  --input "/ruta/al/video plano.mp4" \
  --output-dir "/ruta/a/mis-clips" \
  --mode or
```

Se pueden indicar varias entradas repitiendo `--input`; cada entrada puede ser un archivo o un directorio:

```bash
uv run feat1 --input gallery/video --input "/ruta/a/otro/video.mov"
```

Para ver todas las opciones:

```bash
uv run feat1 --help
```

## Informe

Cada ejecución produce `summary.md` con:

- modo de detección, parámetros, rutas de entrada/salida, herramientas externas y hora de ejecución;
- número de sugerencias de cada detector, candidatos combinados y candidatos omitidos por el descanso;
- para cada clip: archivo de origen, instante detectado, límites solicitados, criterio(s) que lo propusieron y periodo de descanso aplicado;
- una nota sobre los límites de precisión al copiar los flujos sin recodificarlos.

Los criterios del informe describen la señal que disparó la selección; no constituyen una valoración de la calidad del momento.

## Pruebas

En la máquina de ejecución, después de `uv sync`:

```bash
uv run python -m unittest discover -s tests -v
```

Las pruebas unitarias verifican la lógica de ventanas, combinación y descanso. La validación práctica de extracción requiere tener FFmpeg instalado y probar con vídeos reales; no se puede certificar la compatibilidad de cada cámara/contenedor sin esos archivos.

## Referencias de las herramientas

- [FFmpeg: documentación general](https://ffmpeg.org/ffmpeg-all.html) — `-c copy` copia streams sin recodificarlos; el seek/corte con copia puede estar limitado por fotogramas clave.
- [FFmpeg: documentación de ffprobe](https://ffmpeg.org/ffprobe.html) — lectura de información y duración del medio.
- [PySceneDetect: documentación](https://www.scenedetect.com/docs/latest/) — detectores de corte/transición, API y backend OpenCV.
- [OpenCV: documentación](https://docs.opencv.org/) — lectura y procesamiento de fotogramas.
- [uv: documentación](https://docs.astral.sh/uv/) — gestión del proyecto y dependencias.
