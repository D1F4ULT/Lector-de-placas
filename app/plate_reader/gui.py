from __future__ import annotations

from datetime import datetime
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import (
    APP_SUBTITLE,
    APP_TITLE,
    DATETIME_FORMAT,
    DATE_FORMAT,
    IMAGES_DIR,
    VALID_SERVICE_TYPES,
    VALID_VEHICLE_TYPES,
)
from .database import DatabaseManager
from .ocr import DetectionResult, PlateRecognizer, cv2, np
from .reports import (
    build_summary,
    default_report_name,
    ensure_export_dir,
    export_entries_to_excel,
    format_datetime_range,
    parse_date_input,
    period_bounds,
)

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover
    Image = None
    ImageTk = None


PREVIEW_WIDTH = 600
PREVIEW_HEIGHT = 450
AUTO_SCAN_INTERVAL_SECONDS = 2.0


class PlateReaderApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1440x900")
        self.minsize(1180, 760)
        self.configure(bg="#EEF2F5")

        self.db = DatabaseManager()
        self.recognizer = PlateRecognizer()

        self.cap = None
        self.camera_running = False
        self.preview_job = None
        self.preview_image = None
        self.preview_frame = None
        self.current_frame = None
        self.detected_frame = None
        self.detection_in_progress = False
        self.last_auto_scan_at = 0.0
        self.last_detection = DetectionResult()

        self._build_styles()
        self._build_variables()
        self._build_layout()
        self._apply_period("Hoy")
        self.refresh_recent_entries()
        self.refresh_report_entries()
        self._refresh_kpis()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_styles(self) -> None:
        self.option_add("*Font", "{Segoe UI} 10")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background="#EEF2F5", foreground="#14213D")
        style.configure("Card.TFrame", background="#FFFFFF", relief="flat")
        style.configure("Panel.TFrame", background="#DDE7EC")
        style.configure("Header.TLabel", background="#EEF2F5", foreground="#0F172A", font=("{Bahnschrift}", 22, "bold"))
        style.configure("Subheader.TLabel", background="#EEF2F5", foreground="#475569", font=("{Segoe UI}", 11))
        style.configure("CardTitle.TLabel", background="#FFFFFF", foreground="#0F172A", font=("{Segoe UI Semibold}", 11))
        style.configure("Metric.TLabel", background="#FFFFFF", foreground="#0F766E", font=("{Bahnschrift}", 24, "bold"))
        style.configure("MetricMuted.TLabel", background="#FFFFFF", foreground="#64748B", font=("{Segoe UI}", 10))
        style.configure("Accent.TButton", background="#0F766E", foreground="#FFFFFF", borderwidth=0)
        style.map("Accent.TButton", background=[("active", "#115E59")])
        style.configure("Secondary.TButton", background="#C2410C", foreground="#FFFFFF", borderwidth=0)
        style.map("Secondary.TButton", background=[("active", "#9A3412")])
        style.configure("Treeview", rowheight=28, fieldbackground="#FFFFFF", background="#FFFFFF", foreground="#0F172A")
        style.configure("Treeview.Heading", background="#DCEAF1", foreground="#0F172A", font=("{Segoe UI Semibold}", 10))
        style.configure("Notebook", background="#EEF2F5", borderwidth=0)
        style.configure("Notebook.Tab", padding=(16, 10), font=("{Segoe UI Semibold}", 10))

    def _build_variables(self) -> None:
        self.plate_var = tk.StringVar()
        self.vehicle_kind_var = tk.StringVar(value="Vehículo")
        self.service_type_var = tk.StringVar(value="Desconocido")
        self.confidence_var = tk.StringVar(value="0.00")
        self.source_var = tk.StringVar(value="Manual")
        self.status_var = tk.StringVar(value="Listo para capturar o cargar una imagen.")
        self.search_recent_var = tk.StringVar()
        self.auto_mode_var = tk.BooleanVar(value=True)

        self.kpi_today_var = tk.StringVar(value="0")
        self.kpi_last_plate_var = tk.StringVar(value="Sin registros")

        self.report_period_var = tk.StringVar(value="Hoy")
        self.report_start_var = tk.StringVar()
        self.report_end_var = tk.StringVar()
        self.report_plate_filter_var = tk.StringVar()
        self.report_total_var = tk.StringVar(value="0")
        self.report_public_var = tk.StringVar(value="0")
        self.report_private_var = tk.StringVar(value="0")
        self.report_unique_var = tk.StringVar(value="0")

    def _build_layout(self) -> None:
        root = ttk.Frame(self, padding=18)
        root.pack(fill="both", expand=True)

        self._build_header(root)

        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True, pady=(14, 0))

        register_tab = ttk.Frame(notebook, padding=8)
        reports_tab = ttk.Frame(notebook, padding=8)
        notebook.add(register_tab, text="Registro y lectura")
        notebook.add(reports_tab, text="Informes")

        self._build_register_tab(register_tab)
        self._build_reports_tab(reports_tab)

    def _build_header(self, parent: ttk.Frame) -> None:
        header = ttk.Frame(parent)
        header.pack(fill="x")

        left = ttk.Frame(header)
        left.pack(side="left", fill="x", expand=True)

        ttk.Label(left, text=APP_TITLE, style="Header.TLabel").pack(anchor="w")
        ttk.Label(left, text=APP_SUBTITLE, style="Subheader.TLabel").pack(anchor="w", pady=(2, 0))

        cards = ttk.Frame(header)
        cards.pack(side="right")

        self._make_metric_card(cards, "Ingresos hoy", self.kpi_today_var).pack(side="left", padx=(0, 10))
        self._make_metric_card(cards, "Última placa", self.kpi_last_plate_var, metric_style="CardTitle.TLabel").pack(side="left")

    def _build_register_tab(self, parent: ttk.Frame) -> None:
        left = ttk.Frame(parent)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))

        right = ttk.Frame(parent)
        right.pack(side="right", fill="both", expand=True)

        self._build_capture_panel(left)
        self._build_form_panel(left)
        self._build_recent_panel(right)

    def _build_reports_tab(self, parent: ttk.Frame) -> None:
        filters_card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        filters_card.pack(fill="x", pady=(0, 10))

        ttk.Label(filters_card, text="Filtros y generación periódica", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 10))

        ttk.Label(filters_card, text="Periodo").grid(row=1, column=0, sticky="w")
        period_combo = ttk.Combobox(
            filters_card,
            textvariable=self.report_period_var,
            values=["Hoy", "Semana actual", "Últimos 7 días", "Mes actual", "Personalizado"],
            state="readonly",
            width=18,
        )
        period_combo.grid(row=2, column=0, sticky="we", padx=(0, 10))
        period_combo.bind("<<ComboboxSelected>>", self._on_period_change)

        ttk.Label(filters_card, text="Fecha inicial").grid(row=1, column=1, sticky="w")
        ttk.Entry(filters_card, textvariable=self.report_start_var, width=15).grid(row=2, column=1, sticky="we", padx=(0, 10))

        ttk.Label(filters_card, text="Fecha final").grid(row=1, column=2, sticky="w")
        ttk.Entry(filters_card, textvariable=self.report_end_var, width=15).grid(row=2, column=2, sticky="we", padx=(0, 10))

        ttk.Label(filters_card, text="Placa").grid(row=1, column=3, sticky="w")
        ttk.Entry(filters_card, textvariable=self.report_plate_filter_var, width=16).grid(row=2, column=3, sticky="we", padx=(0, 10))

        ttk.Button(filters_card, text="Actualizar", style="Accent.TButton", command=self.refresh_report_entries).grid(row=2, column=4, sticky="we", padx=(0, 10))
        ttk.Button(filters_card, text="Exportar Excel", style="Secondary.TButton", command=self.export_current_report).grid(row=2, column=5, sticky="we")

        periodic_row = ttk.Frame(filters_card)
        periodic_row.grid(row=3, column=0, columnspan=6, sticky="we", pady=(14, 0))
        ttk.Button(periodic_row, text="Reporte diario", command=lambda: self.export_periodic_report("Hoy")).pack(side="left", padx=(0, 8))
        ttk.Button(periodic_row, text="Reporte semanal", command=lambda: self.export_periodic_report("Semana actual")).pack(side="left", padx=(0, 8))
        ttk.Button(periodic_row, text="Reporte mensual", command=lambda: self.export_periodic_report("Mes actual")).pack(side="left")

        metrics = ttk.Frame(parent)
        metrics.pack(fill="x", pady=(0, 10))
        self._make_metric_card(metrics, "Registros", self.report_total_var).pack(side="left", padx=(0, 10))
        self._make_metric_card(metrics, "Público", self.report_public_var).pack(side="left", padx=(0, 10))
        self._make_metric_card(metrics, "Particular", self.report_private_var).pack(side="left", padx=(0, 10))
        self._make_metric_card(metrics, "Placas únicas", self.report_unique_var).pack(side="left")

        table_card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        table_card.pack(fill="both", expand=True)

        ttk.Label(table_card, text="Resultados del informe", style="CardTitle.TLabel").pack(anchor="w")

        columns = ("fecha", "placa", "tipo", "servicio", "origen", "confianza", "notas")
        self.report_tree = ttk.Treeview(table_card, columns=columns, show="headings", height=20)
        headings = {
            "fecha": "Ingreso",
            "placa": "Placa",
            "tipo": "Tipo",
            "servicio": "Servicio",
            "origen": "Origen",
            "confianza": "Conf.",
            "notas": "Observaciones",
        }
        widths = {"fecha": 155, "placa": 110, "tipo": 110, "servicio": 100, "origen": 110, "confianza": 70, "notas": 320}
        for column in columns:
            self.report_tree.heading(column, text=headings[column])
            self.report_tree.column(column, width=widths[column], anchor="center")

        report_scroll = ttk.Scrollbar(table_card, orient="vertical", command=self.report_tree.yview)
        self.report_tree.configure(yscrollcommand=report_scroll.set)
        self.report_tree.pack(side="left", fill="both", expand=True, pady=(12, 0))
        report_scroll.pack(side="right", fill="y", pady=(12, 0))

    def _build_capture_panel(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        card.pack(fill="x", pady=(0, 10))

        ttk.Label(card, text="Captura y lectura OCR", style="CardTitle.TLabel").pack(anchor="w")

        self.preview_frame = ttk.Frame(
            card,
            style="Panel.TFrame",
            padding=8,
            width=PREVIEW_WIDTH,
            height=PREVIEW_HEIGHT,
        )
        self.preview_frame.pack(anchor="center", pady=(12, 10))
        self.preview_frame.pack_propagate(False)
        self.preview_frame.bind("<Configure>", self._on_preview_resize)

        self.preview_label = tk.Label(
            self.preview_frame,
            text="Vista previa de cámara o imagen",
            bg="#DDE7EC",
            fg="#475569",
            anchor="center",
        )
        self.preview_label.pack(fill="both", expand=True)

        controls = ttk.Frame(card)
        controls.pack(fill="x")
        ttk.Button(controls, text="Iniciar cámara", style="Accent.TButton", command=self.start_camera).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Detener cámara", command=self.stop_camera).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Capturar lectura", style="Secondary.TButton", command=self.capture_from_camera).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Cargar imagen", command=self.load_image).pack(side="left")
        ttk.Checkbutton(
            controls,
            text="Modo automático",
            variable=self.auto_mode_var,
            command=self._on_auto_mode_toggle,
        ).pack(side="right")

        ttk.Label(card, textvariable=self.status_var, style="Subheader.TLabel").pack(anchor="w", pady=(10, 0))

    def _build_form_panel(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        card.pack(fill="x")

        ttk.Label(card, text="Registro del ingreso", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=4, sticky="w")

        ttk.Label(card, text="Placa").grid(row=1, column=0, sticky="w", pady=(12, 4))
        ttk.Entry(card, textvariable=self.plate_var, width=20).grid(row=2, column=0, sticky="we", padx=(0, 10))

        ttk.Label(card, text="Tipo de vehículo").grid(row=1, column=1, sticky="w", pady=(12, 4))
        ttk.Combobox(card, textvariable=self.vehicle_kind_var, values=VALID_VEHICLE_TYPES, state="readonly", width=18).grid(row=2, column=1, sticky="we", padx=(0, 10))

        ttk.Label(card, text="Servicio").grid(row=1, column=2, sticky="w", pady=(12, 4))
        ttk.Combobox(card, textvariable=self.service_type_var, values=VALID_SERVICE_TYPES, state="readonly", width=16).grid(row=2, column=2, sticky="we", padx=(0, 10))

        ttk.Label(card, text="Confianza").grid(row=1, column=3, sticky="w", pady=(12, 4))
        ttk.Entry(card, textvariable=self.confidence_var, width=10).grid(row=2, column=3, sticky="we")

        ttk.Label(card, text="Origen de lectura").grid(row=3, column=0, sticky="w", pady=(12, 4))
        ttk.Entry(card, textvariable=self.source_var, state="readonly").grid(row=4, column=0, columnspan=2, sticky="we", padx=(0, 10))

        ttk.Label(card, text="Observaciones").grid(row=3, column=2, columnspan=2, sticky="w", pady=(12, 4))
        self.notes_text = tk.Text(card, height=5, wrap="word", relief="solid", borderwidth=1)
        self.notes_text.grid(row=4, column=2, columnspan=2, sticky="nsew")

        action_row = ttk.Frame(card)
        action_row.grid(row=5, column=0, columnspan=4, sticky="we", pady=(14, 0))
        ttk.Button(action_row, text="Guardar ingreso", style="Accent.TButton", command=self.save_entry).pack(side="left", padx=(0, 8))
        ttk.Button(action_row, text="Limpiar", command=self.clear_form).pack(side="left")

        for index in range(4):
            card.columnconfigure(index, weight=1)
        card.rowconfigure(4, weight=1)

    def _build_recent_panel(self, parent: ttk.Frame) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        card.pack(fill="both", expand=True)

        head = ttk.Frame(card)
        head.pack(fill="x")
        ttk.Label(head, text="Últimos registros", style="CardTitle.TLabel").pack(side="left")
        ttk.Entry(head, textvariable=self.search_recent_var, width=20).pack(side="right", padx=(8, 0))
        ttk.Button(head, text="Filtrar informe por placa", command=self.filter_report_from_recent).pack(side="right")

        columns = ("fecha", "placa", "tipo", "servicio", "origen", "confianza")
        self.recent_tree = ttk.Treeview(card, columns=columns, show="headings", height=24)
        headings = {
            "fecha": "Ingreso",
            "placa": "Placa",
            "tipo": "Tipo",
            "servicio": "Servicio",
            "origen": "Origen",
            "confianza": "Conf.",
        }
        widths = {"fecha": 155, "placa": 110, "tipo": 110, "servicio": 100, "origen": 110, "confianza": 70}
        for column in columns:
            self.recent_tree.heading(column, text=headings[column])
            self.recent_tree.column(column, width=widths[column], anchor="center")

        self.recent_tree.pack(fill="both", expand=True, pady=(12, 0))
        self.recent_tree.bind("<<TreeviewSelect>>", self._on_recent_selected)

    def _make_metric_card(
        self,
        parent: ttk.Frame,
        title: str,
        variable: tk.StringVar,
        metric_style: str = "Metric.TLabel",
    ) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=14)
        ttk.Label(card, text=title, style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=variable, style=metric_style).pack(anchor="w", pady=(6, 0))
        return card

    def start_camera(self) -> None:
        if cv2 is None:
            messagebox.showerror("Cámara no disponible", "Necesitas instalar OpenCV para usar la cámara.")
            return

        if self.camera_running:
            return

        backend = cv2.CAP_DSHOW if os.name == "nt" else 0
        self.cap = cv2.VideoCapture(0, backend)
        if not self.cap or not self.cap.isOpened():
            self.cap = None
            messagebox.showerror("Cámara no disponible", "No fue posible abrir la cámara del equipo.")
            return

        self.camera_running = True
        self.last_auto_scan_at = 0.0
        self._sync_preview_geometry(
            int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
            int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
        )
        self.status_var.set("Cámara activa. Lista para detectar placas.")
        self._update_preview()

    def stop_camera(self) -> None:
        self.camera_running = False
        if self.preview_job is not None:
            self.after_cancel(self.preview_job)
            self.preview_job = None
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.last_auto_scan_at = 0.0
        self.status_var.set("Cámara detenida. Puedes iniciar la cámara o cargar una imagen.")

    def capture_from_camera(self) -> None:
        if not self.camera_running or self.cap is None:
            messagebox.showwarning("Captura", "Primero inicia la cámara.")
            return

        if self.detection_in_progress:
            messagebox.showinfo("Lectura en proceso", "Espera a que termine la lectura actual.")
            return

        if self.current_frame is not None:
            frame = self.current_frame.copy()
        else:
            ok, frame = self.cap.read()
            if not ok:
                messagebox.showerror("Captura", "No se pudo leer un fotograma de la cámara.")
                return

        self.current_frame = frame.copy()
        self.detected_frame = frame.copy()
        self._show_frame(frame)
        self._run_detection(frame)

    def load_image(self) -> None:
        if cv2 is None or np is None:
            messagebox.showerror("OCR", "Necesitas OpenCV y NumPy para cargar imágenes al motor OCR.")
            return

        if self.detection_in_progress:
            messagebox.showinfo("Lectura en proceso", "Espera a que termine la lectura actual.")
            return

        path = filedialog.askopenfilename(
            title="Selecciona una imagen",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")],
        )
        if not path:
            return

        buffer = np.fromfile(path, dtype=np.uint8)
        frame = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
        if frame is None:
            messagebox.showerror("Imagen", "No se pudo abrir la imagen seleccionada.")
            return

        self.current_frame = frame.copy()
        self.detected_frame = frame.copy()
        self._sync_preview_geometry(frame.shape[1], frame.shape[0])
        self._show_frame(frame)
        self._run_detection(frame)

    def _update_preview(self) -> None:
        if not self.camera_running or self.cap is None:
            return

        ok, frame = self.cap.read()
        if ok:
            self.current_frame = frame.copy()
            self._show_frame(frame)
            self._maybe_trigger_auto_detection()

        self.preview_job = self.after(45, self._update_preview)

    def _show_frame(self, frame) -> None:
        if Image is None or ImageTk is None or cv2 is None:
            self.preview_label.configure(text="Vista previa disponible con Pillow", image="")
            return

        display = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        frame_height, frame_width = display.shape[:2]
        target_width, target_height = self._preview_bounds(frame_width, frame_height)
        image = Image.fromarray(display).resize((target_width, target_height), Image.LANCZOS)
        self.preview_image = ImageTk.PhotoImage(image=image)
        self.preview_label.configure(image=self.preview_image, text="")

    def _preview_bounds(self, frame_width: int, frame_height: int) -> tuple[int, int]:
        if self.preview_frame is None:
            return PREVIEW_WIDTH, PREVIEW_HEIGHT

        self.update_idletasks()
        available_width = self.preview_frame.winfo_width() - 16
        available_height = self.preview_frame.winfo_height() - 16

        if available_width <= 1 or available_height <= 1:
            available_width = PREVIEW_WIDTH
            available_height = PREVIEW_HEIGHT

        scale = min(available_width / frame_width, available_height / frame_height)
        scale = max(scale, 0.01)
        return max(1, int(frame_width * scale)), max(1, int(frame_height * scale))

    def _sync_preview_geometry(self, frame_width: int, frame_height: int) -> None:
        if self.preview_frame is None:
            return

        self.preview_frame.configure(width=PREVIEW_WIDTH, height=PREVIEW_HEIGHT)

    def _on_preview_resize(self, _event=None) -> None:
        if self.current_frame is not None:
            self._show_frame(self.current_frame)

    def _maybe_trigger_auto_detection(self) -> None:
        if not self.auto_mode_var.get():
            return
        if not self.camera_running or self.current_frame is None or self.detection_in_progress:
            return
        if self.plate_var.get().strip():
            return

        now = time.monotonic()
        if now - self.last_auto_scan_at < AUTO_SCAN_INTERVAL_SECONDS:
            return

        self.last_auto_scan_at = now
        self._run_detection(self.current_frame.copy(), auto_mode=True)

    def _on_auto_mode_toggle(self) -> None:
        self.last_auto_scan_at = 0.0
        if self.auto_mode_var.get():
            self.status_var.set("Modo automático activado. La cámara analizará placas sin usar Capturar lectura.")
            if self.camera_running and self.current_frame is not None:
                self._maybe_trigger_auto_detection()
        else:
            self.status_var.set("Modo automático desactivado. Usa Capturar lectura para analizar la placa actual.")

    def _run_detection(self, frame, auto_mode: bool = False) -> None:
        if self.detection_in_progress:
            return

        self.detection_in_progress = True
        if not auto_mode:
            self.last_detection = DetectionResult()
            self.plate_var.set("")
            self.vehicle_kind_var.set("Desconocido")
            self.service_type_var.set("Desconocido")
            self.confidence_var.set("0.00")
            self.status_var.set("Procesando lectura de placa...")
            self.source_var.set("Procesando")
            self.configure(cursor="watch")
        else:
            self.status_var.set("Modo automático activo. Analizando la toma actual...")

        worker = threading.Thread(
            target=self._run_detection_worker,
            args=(frame.copy(), auto_mode),
            daemon=True,
        )
        worker.start()

    def _run_detection_worker(self, frame, auto_mode: bool) -> None:
        try:
            result = self.recognizer.process_image(frame)
        except RuntimeError as exc:
            self._finish_detection(frame, auto_mode, error_message=str(exc))
            return
        except Exception as exc:
            self._finish_detection(frame, auto_mode, error_message=f"Ocurrió un error procesando la placa: {exc}")
            return

        self._finish_detection(frame, auto_mode, result=result)

    def _finish_detection(
        self,
        frame,
        auto_mode: bool,
        result: DetectionResult | None = None,
        error_message: str = "",
    ) -> None:
        try:
            self.after(0, self._apply_detection_result, frame, auto_mode, result, error_message)
        except RuntimeError:
            return

    def _apply_detection_result(
        self,
        frame,
        auto_mode: bool,
        result: DetectionResult | None,
        error_message: str,
    ) -> None:
        self.detection_in_progress = False
        self.configure(cursor="")

        if error_message:
            if not auto_mode:
                self.last_detection = DetectionResult()
                self.plate_var.set("")
                self.vehicle_kind_var.set("Desconocido")
                self.service_type_var.set("Desconocido")
                self.confidence_var.set("0.00")
                self.source_var.set("Manual")
                self.status_var.set("La lectura automática falló. Puedes registrar la placa manualmente.")
                messagebox.showerror("OCR", error_message)
            else:
                self.status_var.set("Modo automático activo, pero la lectura falló en esta toma.")
            return

        if result is None:
            if not auto_mode:
                self.last_detection = DetectionResult()
                self.plate_var.set("")
                self.vehicle_kind_var.set("Desconocido")
                self.service_type_var.set("Desconocido")
                self.confidence_var.set("0.00")
                self.source_var.set("Manual")
                self.status_var.set("No se obtuvo respuesta del lector. Puedes registrar la placa manualmente.")
            else:
                self.status_var.set("Modo automático activo. Sin lectura válida en esta toma.")
            return

        if auto_mode and not result.plate:
            self.status_var.set("Modo automático activo. Sin placa válida en esta toma.")
            return

        self.last_detection = result
        self.detected_frame = frame.copy()

        current_plate = self.plate_var.get().strip().upper()
        same_auto_plate = auto_mode and bool(result.plate) and current_plate == result.plate

        if not same_auto_plate:
            self.plate_var.set(result.plate)

        if not same_auto_plate or self.vehicle_kind_var.get() == "Desconocido":
            self.vehicle_kind_var.set(result.vehicle_kind if result.vehicle_kind in VALID_VEHICLE_TYPES else "Desconocido")

        if not same_auto_plate or self.service_type_var.get() == "Desconocido":
            self.service_type_var.set(result.service_type)

        self.confidence_var.set(f"{result.confidence:.2f}")
        self.source_var.set(result.source or "Manual")

        if result.plate:
            if auto_mode:
                self.status_var.set(f"Placa detectada automáticamente: {result.plate} | {result.service_type} | Pulsa Guardar ingreso.")
            else:
                self.status_var.set(f"Placa sugerida: {result.plate} | {result.service_type} | Pulsa Guardar ingreso.")
        elif not auto_mode:
            self.status_var.set("No se detectó una placa válida. Puedes completar el registro manualmente.")

    def save_entry(self) -> None:
        if self.detection_in_progress:
            messagebox.showinfo("Lectura en proceso", "Espera a que termine la lectura antes de guardar.")
            return

        normalized_plate, vehicle_kind = self.recognizer.normalize_plate(self.plate_var.get())
        if not normalized_plate:
            messagebox.showwarning("Registro", "La placa no coincide con un formato colombiano válido.")
            return

        captured_at = datetime.now().strftime(DATETIME_FORMAT)
        notes = self.notes_text.get("1.0", "end").strip()
        service_type = self.service_type_var.get() if self.service_type_var.get() in VALID_SERVICE_TYPES else "Desconocido"
        selected_vehicle_kind = self.vehicle_kind_var.get() if self.vehicle_kind_var.get() in VALID_VEHICLE_TYPES else vehicle_kind
        image_path = self._persist_snapshot(normalized_plate)

        payload = {
            "plate": normalized_plate,
            "normalized_plate": normalized_plate,
            "vehicle_kind": selected_vehicle_kind if selected_vehicle_kind != "Desconocido" else vehicle_kind,
            "service_type": service_type,
            "detection_source": self.source_var.get() or "Manual",
            "confidence": self._safe_confidence(),
            "captured_at": captured_at,
            "notes": notes,
            "image_path": image_path,
            "raw_text": self.last_detection.raw_text if self.last_detection else "",
        }

        self.db.add_entry(payload)
        self.status_var.set(f"Ingreso guardado: {normalized_plate}")
        self.refresh_recent_entries()
        self.refresh_report_entries()
        self._refresh_kpis()
        self.clear_form(keep_status=True)

    def clear_form(self, keep_status: bool = False) -> None:
        self.plate_var.set("")
        self.vehicle_kind_var.set("Vehículo")
        self.service_type_var.set("Desconocido")
        self.confidence_var.set("0.00")
        self.source_var.set("Manual")
        self.notes_text.delete("1.0", "end")
        self.last_detection = DetectionResult()
        self.detected_frame = None
        if not keep_status:
            self.status_var.set("Listo para capturar o cargar una imagen.")

    def refresh_recent_entries(self) -> None:
        entries = self.db.get_recent_entries(limit=50)
        self._load_tree(self.recent_tree, entries)

    def refresh_report_entries(self) -> None:
        try:
            start, end = self._resolve_report_range()
        except ValueError as exc:
            messagebox.showwarning("Fechas", str(exc))
            return

        start_at, end_at = format_datetime_range(start, end)
        entries = self.db.get_entries_between(start_at, end_at, self.report_plate_filter_var.get())
        summary = build_summary(entries)

        self.report_total_var.set(str(summary["total"]))
        self.report_public_var.set(str(summary["publico"]))
        self.report_private_var.set(str(summary["particular"]))
        self.report_unique_var.set(str(summary["placas_unicas"]))
        self._load_tree(self.report_tree, entries)

    def filter_report_from_recent(self) -> None:
        selected = self.recent_tree.selection()
        if selected:
            values = self.recent_tree.item(selected[0], "values")
            self.report_plate_filter_var.set(values[1])
        else:
            self.report_plate_filter_var.set(self.search_recent_var.get().strip().upper())
        self.refresh_report_entries()

    def export_current_report(self) -> None:
        try:
            start, end = self._resolve_report_range()
        except ValueError as exc:
            messagebox.showwarning("Fechas", str(exc))
            return

        self._export_report_for_period(
            start,
            end,
            self.report_plate_filter_var.get().strip(),
            prefix="reporte_placas",
            title=f"Informe de ingresos {start.strftime(DATE_FORMAT)} a {end.strftime(DATE_FORMAT)}",
        )

    def export_periodic_report(self, period_name: str) -> None:
        start, end = period_bounds(period_name)
        self._export_report_for_period(
            start,
            end,
            "",
            prefix=f"reporte_{period_name.lower().replace(' ', '_')}",
            title=f"Informe periódico - {period_name}",
        )

    def _export_report_for_period(
        self,
        start: datetime,
        end: datetime,
        plate_filter: str,
        prefix: str,
        title: str,
    ) -> None:
        start_at, end_at = format_datetime_range(start, end)
        entries = self.db.get_entries_between(start_at, end_at, plate_filter)
        if not entries:
            messagebox.showinfo("Exportación", "No hay registros para exportar en el período seleccionado.")
            return

        summary = build_summary(entries)
        exports_dir = ensure_export_dir()
        path = exports_dir / default_report_name(prefix)

        try:
            output = export_entries_to_excel(entries, summary, path, title)
        except RuntimeError as exc:
            messagebox.showerror("Exportación", str(exc))
            return

        messagebox.showinfo("Exportación", f"Reporte generado en:\n{output}")

    def _resolve_report_range(self) -> tuple[datetime, datetime]:
        period_name = self.report_period_var.get()
        if period_name != "Personalizado":
            return period_bounds(period_name)

        start = parse_date_input(self.report_start_var.get())
        end = parse_date_input(self.report_end_var.get())
        if end < start:
            raise ValueError("La fecha final no puede ser menor que la fecha inicial.")
        start = start.replace(hour=0, minute=0, second=0, microsecond=0)
        end = end.replace(hour=23, minute=59, second=59, microsecond=0)
        return start, end

    def _apply_period(self, period_name: str) -> None:
        if period_name == "Personalizado":
            return
        start, end = period_bounds(period_name)
        self.report_start_var.set(start.strftime(DATE_FORMAT))
        self.report_end_var.set(end.strftime(DATE_FORMAT))
        self.report_period_var.set(period_name)

    def _on_period_change(self, _event=None) -> None:
        self._apply_period(self.report_period_var.get())
        self.refresh_report_entries()

    def _refresh_kpis(self) -> None:
        today_start, today_end = period_bounds("Hoy")
        entries = self.db.get_entries_between(*format_datetime_range(today_start, today_end))
        self.kpi_today_var.set(str(len(entries)))

        recent = self.db.get_recent_entries(limit=1)
        self.kpi_last_plate_var.set(recent[0]["plate"] if recent else "Sin registros")

    def _persist_snapshot(self, plate: str) -> str:
        frame = self.detected_frame if self.detected_frame is not None else self.current_frame
        if cv2 is None or frame is None:
            return ""

        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{plate}.jpg"
        output_path = IMAGES_DIR / filename
        cv2.imwrite(str(output_path), frame)
        return str(output_path)

    def _safe_confidence(self) -> float:
        try:
            return round(float(self.confidence_var.get()), 2)
        except ValueError:
            return 0.0

    def _load_tree(self, tree: ttk.Treeview, entries: list[dict]) -> None:
        for item in tree.get_children():
            tree.delete(item)

        for entry in entries:
            values = (
                entry["captured_at"],
                entry["plate"],
                entry["vehicle_kind"],
                entry["service_type"],
                entry["detection_source"],
                entry["confidence"],
                entry.get("notes", ""),
            )
            if tree is self.recent_tree:
                values = values[:-1]
            tree.insert("", "end", iid=str(entry["id"]), values=values)

    def _on_recent_selected(self, _event=None) -> None:
        selected = self.recent_tree.selection()
        if not selected:
            return

        values = self.recent_tree.item(selected[0], "values")
        self.plate_var.set(values[1])
        self.vehicle_kind_var.set(values[2])
        self.service_type_var.set(values[3])
        self.source_var.set(values[4])
        self.confidence_var.set(str(values[5]))

    def on_close(self) -> None:
        self.stop_camera()
        self.destroy()


def launch_app() -> None:
    app = PlateReaderApp()
    app.mainloop()
