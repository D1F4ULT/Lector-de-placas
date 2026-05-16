from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .config import DATETIME_FORMAT, DOWNLOADS_DIR, EXPORTS_DIR, HEAVY_VEHICLE_TYPES


def parse_date_input(value: str, fallback: datetime | None = None) -> datetime:
    text = value.strip()
    if not text:
        if fallback is None:
            raise ValueError("La fecha no puede estar vacía.")
        return fallback
    return datetime.strptime(text, "%Y-%m-%d")


def period_bounds(period_name: str) -> tuple[datetime, datetime]:
    now = datetime.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=0)

    if period_name == "Hoy":
        return today_start, today_end
    if period_name == "Últimos 7 días":
        return today_start - timedelta(days=6), today_end
    if period_name == "Mes actual":
        month_start = today_start.replace(day=1)
        return month_start, today_end
    if period_name == "Semana actual":
        week_start = today_start - timedelta(days=today_start.weekday())
        return week_start, today_end
    raise ValueError(f"Periodo no soportado: {period_name}")


def build_summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    service_counter = Counter(entry["service_type"] for entry in entries)
    vehicle_counter = Counter(entry["vehicle_kind"] for entry in entries)
    day_counter = Counter(entry["captured_at"][:10] for entry in entries)
    plate_counter = Counter(entry["normalized_plate"] for entry in entries if entry["normalized_plate"])
    heavy_counter = sum(vehicle_counter.get(kind, 0) for kind in HEAVY_VEHICLE_TYPES)
    vehicles_counter = sum(
        count
        for kind, count in vehicle_counter.items()
        if kind not in {"Motocicleta", "Desconocido"}
    )

    return {
        "total": len(entries),
        "publico": service_counter.get("Público", 0),
        "particular": service_counter.get("Particular", 0),
        "desconocido": service_counter.get("Desconocido", 0),
        "vehiculos": vehicles_counter,
        "pesados": heavy_counter,
        "motocicletas": vehicle_counter.get("Motocicleta", 0),
        "placas_unicas": len(plate_counter),
        "dias_con_movimiento": len(day_counter),
        "top_plates": plate_counter.most_common(10),
    }


def ensure_export_dir() -> Path:
    try:
        DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
        return DOWNLOADS_DIR
    except OSError:
        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        return EXPORTS_DIR


def default_report_name(prefix: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{stamp}.xlsx"


def export_entries_to_excel(
    entries: list[dict[str, Any]],
    summary: dict[str, Any],
    output_path: str | Path,
    title: str,
) -> Path:
    try:
        from openpyxl import Workbook
        from openpyxl.drawing.image import Image as OpenpyxlImage
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:
        raise RuntimeError("Debes instalar openpyxl para exportar informes a Excel.") from exc

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "Resumen"
    data_sheet = workbook.create_sheet("Registros")

    title_fill = PatternFill("solid", fgColor="0F766E")
    heading_fill = PatternFill("solid", fgColor="E2E8F0")
    title_font = Font(bold=True, color="FFFFFF", size=12)
    heading_font = Font(bold=True)

    summary_sheet["A1"] = title
    summary_sheet["A1"].fill = title_fill
    summary_sheet["A1"].font = title_font
    summary_sheet.merge_cells("A1:B1")

    summary_rows = [
        ("Total registros", summary["total"]),
        ("Servicio público", summary["publico"]),
        ("Servicio particular", summary["particular"]),
        ("Servicio desconocido", summary["desconocido"]),
        ("Vehículos", summary["vehiculos"]),
        ("Vehículos pesados", summary["pesados"]),
        ("Motocicletas", summary["motocicletas"]),
        ("Placas únicas", summary["placas_unicas"]),
        ("Días con movimiento", summary["dias_con_movimiento"]),
    ]

    row_index = 3
    for label, value in summary_rows:
        summary_sheet.cell(row=row_index, column=1, value=label)
        summary_sheet.cell(row=row_index, column=2, value=value)
        row_index += 1

    summary_sheet.cell(row=row_index + 1, column=1, value="Placas más frecuentes").font = heading_font
    row_index += 2

    for plate, amount in summary["top_plates"]:
        summary_sheet.cell(row=row_index, column=1, value=plate)
        summary_sheet.cell(row=row_index, column=2, value=amount)
        row_index += 1

    headers = [
        "ID",
        "Fecha ingreso",
        "Placa",
        "Placa normalizada",
        "Tipo vehículo",
        "Servicio",
        "Origen",
        "Confianza",
        "Observaciones",
        "Imagen",
        "Texto OCR",
    ]

    for column, header in enumerate(headers, start=1):
        cell = data_sheet.cell(row=1, column=column, value=header)
        cell.fill = heading_fill
        cell.font = heading_font
        cell.alignment = Alignment(horizontal="center")

    for row, entry in enumerate(entries, start=2):
        data_sheet.cell(row=row, column=1, value=entry["id"])
        data_sheet.cell(row=row, column=2, value=entry["captured_at"])
        data_sheet.cell(row=row, column=3, value=entry["plate"])
        data_sheet.cell(row=row, column=4, value=entry["normalized_plate"])
        data_sheet.cell(row=row, column=5, value=entry["vehicle_kind"])
        data_sheet.cell(row=row, column=6, value=entry["service_type"])
        data_sheet.cell(row=row, column=7, value=entry["detection_source"])
        data_sheet.cell(row=row, column=8, value=entry["confidence"])
        data_sheet.cell(row=row, column=9, value=entry["notes"])
        data_sheet.cell(row=row, column=11, value=entry["raw_text"])

        image_raw = str(entry.get("image_path", "")).strip()
        image_path = Path(image_raw) if image_raw else None
        if image_path is not None and image_path.exists():
            try:
                image = OpenpyxlImage(str(image_path))
                _scale_image(image, max_width=120, max_height=80)
                data_sheet.add_image(image, f"J{row}")
                data_sheet.row_dimensions[row].height = max(60, image.height * 0.75)
            except Exception:
                data_sheet.cell(row=row, column=10, value="Imagen no disponible")
        else:
            data_sheet.cell(row=row, column=10, value="Sin imagen")

    _autofit(summary_sheet)
    _autofit(data_sheet)
    data_sheet.column_dimensions["J"].width = 18
    data_sheet.column_dimensions["K"].width = 22
    data_sheet.auto_filter.ref = data_sheet.dimensions

    workbook.save(output)
    return output


def format_datetime_range(start: datetime, end: datetime) -> tuple[str, str]:
    return start.strftime(DATETIME_FORMAT), end.strftime(DATETIME_FORMAT)


def _autofit(sheet) -> None:
    from openpyxl.utils import get_column_letter

    for column_cells in sheet.columns:
        max_length = 0
        column_index = column_cells[0].column
        for cell in column_cells:
            value = "" if cell.value is None else str(cell.value)
            max_length = max(max_length, len(value))
        width = min(max_length + 3, 45)
        sheet.column_dimensions[get_column_letter(column_index)].width = width


def _scale_image(image, max_width: int, max_height: int) -> None:
    if image.width <= 0 or image.height <= 0:
        return

    scale = min(max_width / image.width, max_height / image.height, 1)
    image.width = int(image.width * scale)
    image.height = int(image.height * scale)
