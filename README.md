# Control de Ingreso Vehicular con Lector de Placas

Aplicación de escritorio para registrar el ingreso de vehículos a un centro empresarial o industrial en Colombia. Incluye lectura OCR de placas, clasificación aproximada entre servicio público y particular, almacenamiento local en SQLite, visualización de los últimos registros y exportación de informes a Excel.

## Funcionalidades

- Interfaz gráfica de escritorio con `tkinter`.
- Captura desde cámara web o carga de imágenes.
- Modo automático de lectura mientras la cámara está activa.
- Normalización de placas colombianas.
- Soporte para placas de vehículo (`ABC123`) y motocicleta (`ABC12D`).
- Tipos de vehículo ampliados para operación industrial: camioneta, camión, furgón, volqueta, bus, mula, tractomula, remolque y más.
- Clasificación estimada de `Público` o `Particular` a partir del color predominante de la placa.
- Registro manual cuando el OCR necesita corrección.
- Historial reciente de ingresos.
- Informes por día, semana, últimos 7 días, mes actual o rango personalizado.
- Exportación a Excel en la carpeta `Descargas`, con hoja de resumen, hoja detallada e imagen incrustada.

## Estructura

- `main.py`: punto de entrada.
- `app/plate_reader/database.py`: base de datos SQLite.
- `app/plate_reader/ocr.py`: detección de placa y OCR.
- `app/plate_reader/gui.py`: interfaz gráfica.
- `app/plate_reader/reports.py`: reportes y exportación Excel.
- `data/`: base de datos e imágenes capturadas.
- `exports/`: archivos Excel generados.

## Requisitos

- Python 3.12 o superior
- Cámara web si quieres captura en vivo
- Dependencias de Python:

```bash
pip install -r requirements.txt
```

## Nota sobre OCR

La aplicación soporta dos motores OCR:

- `easyocr`: recomendado para una instalación Python pura.
- `pytesseract`: útil si ya tienes Tesseract instalado en Windows.

Si ninguno está instalado, la aplicación sigue funcionando en modo manual para registrar ingresos y exportar reportes.

## Ejecución

```bash
python main.py
```

## Ejecutable para Windows

Ya quedó preparado el empaquetado con PyInstaller.

- Script de build: `build_exe.ps1`
- Especificación de PyInstaller: `LectorPlacas.spec`
- Ejecutable generado: `dist/LectorPlacasColombia/LectorPlacasColombia.exe`
- Paquete comprimido para llevar a otra máquina: `LectorPlacasColombia.zip`

Para reconstruir el programa:

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

Cuando la app se ejecuta como programa, la base de datos y las imágenes ya no se guardan dentro del repo. Se almacenan en:

- `%LOCALAPPDATA%\LectorPlacas\data\`

## Flujo sugerido

1. Inicia la cámara o carga una imagen.
2. Usa el modo automático o el botón `Capturar lectura`.
3. Verifica la placa sugerida y ajusta el tipo de servicio si hace falta.
4. Selecciona el tipo de vehículo más específico si aplica.
5. Guarda el ingreso.
6. Consulta los últimos registros.
7. Genera reportes diarios, semanales, mensuales o personalizados y expórtalos a Excel.

## Base de datos

Los registros se almacenan localmente en:

- `data/plate_reader.db`

Las capturas asociadas se guardan en:

- `data/images/`

## Mejoras recomendadas para producción

- Integrar una cámara fija IP para el acceso vehicular.
- Entrenar un detector específico de placas colombianas con YOLO.
- Agregar control de usuarios y turnos de portería.
- Registrar foto del vehículo completo y documento del conductor.
- Integrar barrera o talanquera automática.
