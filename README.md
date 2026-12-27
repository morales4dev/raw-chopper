# RawChopper
Turn long, boring raw videos into bite-sized clips ready for social media.

## Features 

### feat1: extracción automática de clips

`feat1` analiza grabaciones de la DJI Osmo Pocket 3 y vídeos de la Insta360 X3 que ya hayan sido convertidos a vídeo plano. Busca cambios visuales candidatos y extrae clips breves sin volver a codificar el vídeo. No monta una secuencia ni añade música: el montaje queda para feat3 o para un editor de vídeo.

El análisis es heurístico: detecta cambios de imagen/luminosidad y cortes de escena, no reconoce semánticamente curvas, a tu perra ni qué momento es interesante. Vibraciones, movimiento normal de la moto, sombras y exposición automática pueden generar falsos positivos. Los valores iniciales son provisionales y están pensados para probarse y ajustarse con grabaciones reales.

### feat2: escaleta musical

`feat2` analiza una pista de `gallery/music/` y genera una **escaleta**: la lista de huecos consecutivos (inicio, fin, duración) en los que se dividirá la canción, pensados para que feat3 los rellene con clips. feat2 no lee vídeo, no monta nada y no modifica el audio.

Los huecos se alinean con el ritmo: las partes fuertes de la canción producen huecos cortos y las suaves, huecos largos. Ver [Ejecutar feat2](#ejecutar-feat2).

## Estructura

```text
.
├── gallery/
│   ├── video/       # Vídeos fuente (feat1): Pocket 3 o Insta360 ya aplanada
│   ├── music/       # Pistas de audio (feat2)
│   └── export/      # Una carpeta de resultados por ejecución
├── scripts/         # Atajos para ejecutar desde cualquier directorio
│   ├── run-feat1.sh 
│   └── run-feat2.sh
├── src/
│   ├── clip_extractor/     # feat1
│   ├── track_breakdown/    # feat2
│   └── rawchopper_common/  # utilidades compartidas (FFmpeg, archivos, argumentos)
├── tests/
├── pyproject.toml
└── README.md
```

Los archivos de vídeo y audio de las carpetas `gallery/` no se incluyen en el control de versiones.

## Requisitos

- Ubuntu 22.04.
- Python 3.10 o posterior.
- `uv`, para crear y mantener el entorno del proyecto.
- `ffmpeg` y `ffprobe`, instalados como utilidades del sistema.
- El paquete Python `scenedetect`, que incluye PySceneDetect y su backend OpenCV (feat1).
- El paquete Python `librosa`, para el análisis de tempo, beats y energía (feat2).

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
- Para feat2, copia las pistas de música a `gallery/music/`. Se buscan recursivamente; las extensiones reconocidas son MP3, WAV, FLAC, M4A, AAC, OGG, Opus y AIFF. FFmpeg decodifica el audio, así que vale cualquier formato que FFmpeg sepa leer con esas extensiones.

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

## Ejecutar feat2

Desde la raíz del proyecto:

```bash
uv run feat2
```

O con el atajo:

```bash
bash scripts/run-feat2.sh
```

De forma predeterminada analiza `gallery/music/` y crea `gallery/export/escaleta-<fecha-y-hora>/` con, por cada pista:

- `NNN_<pista>.escaleta.json`: la escaleta legible por máquina (para feat3);
- `NNN_<pista>.escaleta.md`: la misma escaleta en una tabla legible;

y un `summary.md` con el resumen de todas las pistas.

### Cómo se calculan los huecos

1. FFmpeg decodifica la pista a mono y librosa estima el tempo y la posición de cada beat.
2. Cada beat recibe una energía entre 0 y 1: el volumen medio (RMS) hasta el siguiente beat, normalizado dentro de la propia pista (0 = el beat más suave, 1 = el más fuerte). Es relativa: una canción entera muy fuerte no da huecos todos cortos.
3. Los compases se suponen de `--beats-per-bar` beats contados desde el primer beat detectado. No se detecta el tiempo fuerte real, así que la fase del compás puede estar desplazada.
4. Avanzando desde el segundo 0, la duración deseada de cada hueco depende de la energía de los próximos segundos: energía alta → cerca de `--min-slot`; baja → cerca de `--max-slot`.
5. El final del hueco se ajusta al inicio de compás más cercano dentro de los límites; si no hay ninguno, al beat más cercano; y si no hay beats, se deja libre. Se acepta una tolerancia de 0,1 s para absorber la imprecisión del detector de beats.
6. Los huecos cubren toda la pista sin solapes y ninguno, salvo que la pista entera sea más corta, dura menos de `--min-slot`. Si un resto no se puede repartir dentro de los límites, el último hueco puede superar `--max-slot`; el informe lo avisa.

### Parámetros de feat2

| Opción | Valor inicial | Descripción |
|---|---:|---|
| `--input` | `gallery/music` | Archivo o carpeta de audio; se puede repetir. |
| `--output-dir` | `gallery/export` | Carpeta base donde se crea `escaleta-<fecha-y-hora>/`. |
| `--min-slot` | `2` segundos | Hueco más corto (pasajes más fuertes). |
| `--max-slot` | `6` segundos | Hueco más largo (pasajes más suaves). |
| `--beats-per-bar` | `4` | Beats por compás; los finales de hueco prefieren inicios de compás. |
| `--target-duration` | pista completa | Solo genera la escaleta de los primeros N segundos (p. ej. `30` para un reel). |

Ejemplo: escaleta de los primeros 30 segundos con huecos de 1,5 a 4 segundos:

```bash
uv run feat2 --input "gallery/music/mi cancion.mp3" --target-duration 30 --min-slot 1.5 --max-slot 4
```

### Formato de la escaleta (JSON)

```json
{
  "format_version": 1,
  "source": "gallery/music/mi cancion.mp3",
  "track_duration": 183.4,
  "breakdown_duration": 30.0,
  "tempo_bpm": 117.45,
  "settings": {"min_slot": 1.5, "max_slot": 4.0, "beats_per_bar": 4, "target_duration": 30.0},
  "warnings": [],
  "beats": [0.023, 0.534, 1.045],
  "slots": [
    {"index": 1, "start": 0.0, "end": 4.087, "duration": 4.087, "energy": 0.12, "beat_count": 8, "anchor": "bar"}
  ]
}
```

`anchor` indica a qué se ajustó el final del hueco: `bar` (inicio de compás), `beat`, `free` (sin beat cercano) o `end` (final de la escaleta).

Igual que feat1, el análisis es heurístico: tempo, beats y energía son estimaciones y conviene revisarlas con canciones reales antes de dar los valores por buenos.

## Pruebas

En la máquina de ejecución, después de `uv sync`:

```bash
uv run python -m unittest discover -s tests -v
```

Las pruebas unitarias verifican la lógica de ventanas, combinación y descanso de feat1, y la construcción de huecos y el cálculo de energía de feat2 con beats sintéticos. La validación práctica de extracción requiere tener FFmpeg instalado y probar con vídeos reales; no se puede certificar la compatibilidad de cada cámara/contenedor sin esos archivos. Del mismo modo, la calidad de la escaleta solo se puede valorar con canciones reales.

## Referencias de las herramientas

- [FFmpeg: documentación general](https://ffmpeg.org/ffmpeg-all.html) — `-c copy` copia streams sin recodificarlos; el seek/corte con copia puede estar limitado por fotogramas clave.
- [FFmpeg: documentación de ffprobe](https://ffmpeg.org/ffprobe.html) — lectura de información y duración del medio.
- [PySceneDetect: documentación](https://www.scenedetect.com/docs/latest/) — detectores de corte/transición, API y backend OpenCV.
- [OpenCV: documentación](https://docs.opencv.org/) — lectura y procesamiento de fotogramas.
- [librosa: documentación](https://librosa.org/doc/latest/) — seguimiento de beats (`beat_track`) y energía RMS.
- [uv: documentación](https://docs.astral.sh/uv/) — gestión del proyecto y dependencias.
