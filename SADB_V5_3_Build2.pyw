import os
import re
import sys
import struct
import datetime
import ctypes
from ctypes import wintypes
import subprocess
import threading
import urllib.request
import zipfile
import shutil
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_VERSION = "V5.3"
BUILD_NUMBER = "Build 2"
FULL_TITLE = f"SADB МУЛЬТИ-ИНСТРУМЕНТ {APP_VERSION} ({BUILD_NUMBER})"

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = APP_DIR

BACKUP_DIR = r"C:\adb\backup"
DEFAULT_ADB_DIR = r"C:\adb"
PLATFORM_TOOLS_URL = "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class ToolTip:
    """Лёгкие всплывающие подсказки при наведении курсора на кнопки и виджеты."""
    def __init__(self, widget, text, delay=350):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip_window = None
        self._after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, event=None):
        self._hide()
        self._after_id = self.widget.after(self.delay, self._show)

    def _show(self):
        if self.tip_window or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 18
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        try:
            tw.attributes("-topmost", True)
        except Exception:
            pass
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.text,
            justify="left",
            background="#22222a",
            foreground="#f5f5f5",
            relief="solid",
            borderwidth=1,
            highlightbackground="#7c4dff",
            highlightthickness=1,
            font=("Segoe UI", 9),
            padx=9,
            pady=5,
            wraplength=320,
        )
        label.pack()

    def _hide(self, event=None):
        if self._after_id:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.tip_window:
            try:
                self.tip_window.destroy()
            except Exception:
                pass
            self.tip_window = None


def find_icon_asset(filename):
    for base in (APP_DIR, BUNDLE_DIR):
        candidate = os.path.join(base, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


def convert_png_to_ico(png_path, ico_path):
    try:
        from PIL import Image
        img = Image.open(png_path).convert("RGBA")
        img.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return True
    except Exception:
        pass

    try:
        with open(png_path, "rb") as f:
            png_bytes = f.read()
        if png_bytes[:8] != b"\x89PNG\r\n\x1a\n":
            return False
        width, height = struct.unpack(">II", png_bytes[16:24])
        w_byte = 0 if width >= 256 else width
        h_byte = 0 if height >= 256 else height
        ico_header = struct.pack("<HHH", 0, 1, 1)
        ico_entry = struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(png_bytes), 22)
        with open(ico_path, "wb") as f:
            f.write(ico_header + ico_entry + png_bytes)
        return True
    except Exception:
        return False


def prepare_app_icons():
    ico_root = os.path.join(APP_DIR, "ecco.ico")
    found_ico = find_icon_asset("ecco.ico")
    found_png = find_icon_asset("ecco.png")

    if not found_ico and found_png:
        if convert_png_to_ico(found_png, ico_root):
            found_ico = ico_root

    return found_ico, found_png


def parse_apk_paths_from_text(content):
    """Извлекает пути к .apk из строк .bat / .txt."""
    results = []
    seen = set()

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("::") or line.startswith("#") or line.lower().startswith("rem "):
            continue

        quoted_matches = re.findall(r'"([^"]+\.apk)"', line, flags=re.IGNORECASE)
        if quoted_matches:
            for m in quoted_matches:
                p = os.path.normpath(m.strip())
                if p.lower() not in seen:
                    seen.add(p.lower())
                    results.append(p)
            continue

        cleaned = re.sub(r'^adb(?:\.exe)?\s+install(?:-multiple)?(?:\s+-[a-zA-Z]+)*\s+', '', line, flags=re.IGNORECASE).strip()
        cleaned = cleaned.strip('"').strip("'").strip()
        if cleaned.lower().endswith(".apk"):
            p = os.path.normpath(cleaned)
            if p.lower() not in seen:
                seen.add(p.lower())
                results.append(p)

    return results


def parse_uninstall_packages_from_text(content):
    """
    Извлекает имена пакетов для удаления из строк формата:
    - adb shell pm uninstall --user 0 com.example.app
    - adb shell pm uninstall -k --user 0 com.example.app
    - pm uninstall --user 0 com.example.app
    - package:com.example.app
    - com.example.app
    """
    results = []
    seen = set()

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("::") or line.startswith("#") or line.lower().startswith("rem ") or line.startswith("@echo"):
            continue

        cleaned = re.sub(r'^(?:adb(?:\.exe)?\s+)?(?:shell\s+)?(?:pm\s+uninstall(?:\s+-k)?(?:\s+--user\s+\d+)?\s+)?', '', line, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r'^package:', '', cleaned, flags=re.IGNORECASE).strip()
        cleaned = cleaned.strip('"').strip("'").strip()

        if cleaned:
            pkg = cleaned.split()[0]
            if "." in pkg and not pkg.lower().endswith(".apk") and pkg not in seen:
                seen.add(pkg)
                results.append(pkg)

    return results


class WindowsFileDropHook:
    """Безопасный перехватчик Drag & Drop файлов из Проводника Windows (WM_DROPFILES)."""
    WM_DROPFILES = 0x0233
    WM_NCDESTROY = 0x0082
    GWL_WNDPROC = -4

    def __init__(self, tk_window, callback):
        self.tk_window = tk_window
        self.callback = callback
        self._old_wndproc = 0
        self._new_wndproc = None
        self._set_window_long = None
        self._call_window_proc = None
        self.hwnd = None
        self.active = False

        if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
            return

        # В IDLE перехват WndProc часто вызывает Access Violation при закрытии/перерисовке
        if "idlelib" in sys.modules:
            raise RuntimeError("запуск из IDLE: нативный WndProc-хук отключён для стабильности")

        self.tk_window.update_idletasks()
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32

        hwnd = user32.GetParent(self.tk_window.winfo_id()) or self.tk_window.winfo_id()
        self.hwnd = hwnd

        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        self._set_window_long = user32.SetWindowLongPtrW
        self._set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, WNDPROC]
        self._set_window_long.restype = LRESULT

        self._call_window_proc = user32.CallWindowProcW
        self._call_window_proc.argtypes = [LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self._call_window_proc.restype = LRESULT

        shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
        shell32.DragAcceptFiles(self.hwnd, True)

        def wndproc(h, msg, wparam, lparam):
            try:
                if msg == self.WM_DROPFILES:
                    self._handle_drop(wparam)
                    return 0
                old_proc = self._old_wndproc
                if old_proc:
                    res = self._call_window_proc(old_proc, h, msg, wparam, lparam)
                    if msg == self.WM_NCDESTROY:
                        self._old_wndproc = 0
                    return res
                return user32.DefWindowProcW(h, msg, wparam, lparam)
            except Exception:
                return 0

        self._new_wndproc = WNDPROC(wndproc)
        prev = self._set_window_long(self.hwnd, self.GWL_WNDPROC, self._new_wndproc)
        if not prev:
            self._new_wndproc = None
            return
        self._old_wndproc = prev
        self.active = True

    def unhook(self):
        if not self.active or not self.hwnd or not self._old_wndproc:
            return
        try:
            user32 = ctypes.windll.user32
            LRESULT = ctypes.c_ssize_t
            restore = user32.SetWindowLongPtrW
            restore.argtypes = [wintypes.HWND, ctypes.c_int, LRESULT]
            restore.restype = LRESULT
            restore(self.hwnd, self.GWL_WNDPROC, self._old_wndproc)
        except Exception:
            pass
        finally:
            self._old_wndproc = 0
            self.active = False

    def _handle_drop(self, hdrop):
        try:
            shell32 = ctypes.windll.shell32
            count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
            files = []
            for i in range(count):
                length = shell32.DragQueryFileW(hdrop, i, None, 0) + 1
                buf = ctypes.create_unicode_buffer(length)
                shell32.DragQueryFileW(hdrop, i, buf, length)
                files.append(buf.value)
            if files:
                self.tk_window.after(0, lambda f=files: self.callback(f))
        finally:
            ctypes.windll.shell32.DragFinish(hdrop)


class SADBFullApp(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title(FULL_TITLE)
        self.geometry("1040x740")
        self.minsize(920, 650)
        self.configure(bg="#181818")

        self.ico_path, self.png_path = prepare_app_icons()
        self.apply_window_icon()

        self.devices_map = {}
        self._drop_hook = None

        self.setup_styles()
        self.create_sidebar()
        self.create_main_area()
        self.create_console_area()

        try:
            self._drop_hook = WindowsFileDropHook(self, self.handle_dropped_files)
        except Exception as e:
            self.log(f"[!] Drag & Drop в режиме выбора файлов ({e}).")

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.log(f"{FULL_TITLE} запущен.")
        if self._drop_hook and self._drop_hook.active:
            self.log("Drag & Drop активен: перетаскивание работает в соответствии с открытой вкладкой (Установка или Удаление).")
        self.log("Подсказки активны: наведите курсор на любую кнопку, чтобы увидеть её описание.")
        if self.ico_path or self.png_path:
            self.log(f"Иконка загружена: {os.path.basename(self.ico_path or self.png_path)}")
        else:
            self.log("[!] Файлы ecco.png / ecco.ico не найдены в корне папки.")

        self.refresh_adb_status_and_devices()

    def on_close(self):
        if self._drop_hook:
            self._drop_hook.unhook()
        self.destroy()

    def apply_window_icon(self):
        if self.ico_path and os.path.isfile(self.ico_path):
            try:
                self.iconbitmap(self.ico_path)
            except Exception:
                pass
        if self.png_path and os.path.isfile(self.png_path):
            try:
                self._icon_photo = tk.PhotoImage(file=self.png_path)
                self.iconphoto(True, self._icon_photo)
            except Exception:
                pass

    def setup_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("TNotebook", background="#181818", borderwidth=0)
        style.configure("TNotebook.Tab", background="#282828", foreground="#cccccc", padding=[14, 7], font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", "#0078d7")], foreground=[("selected", "#ffffff")])

        style.configure("Dark.TFrame", background="#202020")
        style.configure("Card.TFrame", background="#2a2a2a")
        style.configure("Dark.TLabel", background="#202020", foreground="#ffffff", font=("Segoe UI", 10))
        style.configure("Card.TLabel", background="#2a2a2a", foreground="#ffffff", font=("Segoe UI", 10))

        style.configure("Accent.TButton", background="#0078d7", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=[11, 5], borderwidth=0)
        style.map("Accent.TButton", background=[("active", "#1084e0")])

        style.configure("Success.TButton", background="#27ae60", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=[11, 5], borderwidth=0)
        style.map("Success.TButton", background=[("active", "#2ecc71")])

        style.configure("Purple.TButton", background="#8e44ad", foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=[11, 5], borderwidth=0)
        style.map("Purple.TButton", background=[("active", "#9b59b6")])

        style.configure("Danger.TButton", background="#c0392b", foreground="#ffffff", font=("Segoe UI", 9, "bold"), padding=[10, 5], borderwidth=0)
        style.map("Danger.TButton", background=[("active", "#e74c3c")])

        style.configure("Dark.TCombobox", fieldbackground="#2d2d2d", background="#2d2d2d", foreground="#ffffff")
        self.option_add("*TCombobox*Listbox.background", "#2d2d2d")
        self.option_add("*TCombobox*Listbox.foreground", "#ffffff")
        self.option_add("*TCombobox*Listbox.selectBackground", "#0078d7")

    def get_adb_path(self):
        candidates = [
            os.path.join(APP_DIR, "adb.exe"),
            os.path.join(DEFAULT_ADB_DIR, "adb.exe"),
        ]
        for path in candidates:
            if os.path.isfile(path):
                return path
        sys_adb = shutil.which("adb")
        if sys_adb:
            return sys_adb
        return None

    def run_adb(self, args, device_serial=None, timeout=30):
        adb = self.get_adb_path()
        if not adb:
            return False, "adb.exe не найден! Нажмите 'Скачать утилиты ADB'."

        cmd = [adb]
        if device_serial:
            cmd.extend(["-s", device_serial])
        cmd.extend(args)

        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=CREATE_NO_WINDOW,
            )
            out = (res.stdout + "\n" + res.stderr).strip()
            return res.returncode == 0, out
        except subprocess.TimeoutExpired:
            return False, "Таймаут выполнения команды ADB (сессия зависла)."
        except Exception as e:
            return False, f"Ошибка запуска ADB: {e}"

    def get_selected_serial(self):
        val = self.device_combo.get()
        return self.devices_map.get(val)

    def write_report_to_source_dir(self, source_file, title, lines):
        """Сохраняет подробный текстовый отчёт в ту же папку, где лежит исходный .bat / .txt файл."""
        try:
            target_dir = os.path.dirname(os.path.abspath(source_file)) if source_file else APP_DIR
            base_name = os.path.splitext(os.path.basename(source_file))[0] if source_file else "SADB_Report"
            ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            report_path = os.path.join(target_dir, f"{base_name}_отчет_{ts}.txt")

            with open(report_path, "w", encoding="utf-8-sig") as f:
                f.write("====================================================\n")
                f.write(f"{FULL_TITLE} — {title}\n")
                f.write(f"Дата и время: {datetime.datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n")
                if source_file:
                    f.write(f"Исходный файл: {source_file}\n")
                f.write("====================================================\n\n")
                for line in lines:
                    f.write(line + "\n")

            self.log(f"📝 Отчёт сохранён в ту же папку: {report_path}")
        except Exception as e:
            self.log(f"[!] Не удалось сохранить файл отчёта: {e}")

    def create_sidebar(self):
        sidebar = tk.Frame(self, bg="#121212", width=260)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        tk.Label(sidebar, text=f"🤖 SADB {APP_VERSION}", bg="#121212", fg="#ffffff", font=("Segoe UI", 18, "bold")).pack(pady=(18, 2))
        tk.Label(sidebar, text=f"Android Debug Tool • {BUILD_NUMBER}", bg="#121212", fg="#00e676", font=("Segoe UI", 9, "bold")).pack(pady=(0, 14))

        status_box = tk.Frame(sidebar, bg="#1e1e1e", bd=1, relief="flat")
        status_box.pack(fill="x", padx=14, pady=5)

        self.adb_status_lbl = tk.Label(status_box, text="● ADB: Проверка...", bg="#1e1e1e", fg="#f1c40f", font=("Segoe UI", 10, "bold"))
        self.adb_status_lbl.pack(anchor="w", padx=10, pady=(8, 4))

        self.device_combo = ttk.Combobox(
            status_box,
            values=["Поиск устройств..."],
            state="readonly",
            style="Dark.TCombobox",
        )
        self.device_combo.current(0)
        self.device_combo.pack(fill="x", padx=10, pady=(2, 6))
        ToolTip(self.device_combo, "Выберите подключённое Android-устройство (по USB или Wi-Fi), с которым будут выполняться все команды.")

        btn_refresh = tk.Button(
            status_box,
            text="🔄 Обновить соединения",
            bg="#2d2d2d",
            fg="#ffffff",
            activebackground="#3d3d3d",
            activeforeground="#ffffff",
            font=("Segoe UI", 8, "bold"),
            relief="flat",
            pady=5,
            cursor="hand2",
            command=self.refresh_adb_status_and_devices,
        )
        btn_refresh.pack(fill="x", padx=10, pady=(0, 8))
        ToolTip(btn_refresh, "Повторно проверяет наличие adb.exe и обновляет список подключённых устройств (adb devices -l).")

        btn_fix = tk.Button(
            sidebar,
            text="⚡ Сброс сессий (Fix Offline)",
            bg="#d35400",
            fg="#ffffff",
            activebackground="#e67e22",
            activeforeground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            pady=7,
            cursor="hand2",
            command=self.action_fix_offline,
        )
        btn_fix.pack(fill="x", padx=14, pady=10)
        ToolTip(btn_fix, "Принудительно отключает зависшие Wi-Fi/USB сессии, перезапускает процесс adb.exe и заново запускает сервер ADB. Помогает при статусе offline.")

        tk.Label(sidebar, text="БЫСТРАЯ ПЕРЕЗАГРУЗКА", bg="#121212", fg="#777777", font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=16, pady=(10, 5))

        reboot_items = [
            ("🔁 Перезагрузка (System)", [], "Обычная перезагрузка выбранного устройства в систему Android."),
            ("🛠 Режим Recovery", ["recovery"], "Перезагружает устройство в меню восстановления (Recovery / TWRP)."),
            ("⚙ Bootloader / Fastboot", ["bootloader"], "Перезагружает устройство в режим загрузчика (Bootloader / Fastboot)."),
        ]
        for title, mode, tip in reboot_items:
            b = tk.Button(
                sidebar,
                text=title,
                bg="#263238",
                fg="#ffffff",
                activebackground="#37474f",
                activeforeground="#ffffff",
                font=("Segoe UI", 9),
                relief="flat",
                pady=6,
                cursor="hand2",
                command=lambda m=mode, t=title: self.action_reboot(m, t),
            )
            b.pack(fill="x", padx=14, pady=3)
            ToolTip(b, tip)

        btn_dl_adb = tk.Button(
            sidebar,
            text="⬇ Скачать утилиты ADB",
            bg="#27ae60",
            fg="#ffffff",
            activebackground="#2ecc71",
            activeforeground="#ffffff",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            pady=8,
            cursor="hand2",
            command=self.action_download_adb,
        )
        btn_dl_adb.pack(side="bottom", fill="x", padx=14, pady=16)
        ToolTip(btn_dl_adb, r"Скачивает официальный архив Android Platform Tools (Google) и распаковывает adb.exe в папку C:\adb.")

    def create_main_area(self):
        right_container = tk.Frame(self, bg="#181818")
        right_container.pack(side="right", fill="both", expand=True, padx=16, pady=14)
        self.right_container = right_container

        self.notebook = ttk.Notebook(right_container)
        self.notebook.pack(fill="both", expand=True)

        self.tab_connect = ttk.Frame(self.notebook, style="Dark.TFrame")
        self.tab_apps = ttk.Frame(self.notebook, style="Dark.TFrame")
        self.tab_clean = ttk.Frame(self.notebook, style="Dark.TFrame")
        self.tab_launch = ttk.Frame(self.notebook, style="Dark.TFrame")

        self.notebook.add(self.tab_connect, text="  🔌 1. Подключение  ")
        self.notebook.add(self.tab_apps, text="  📦 2. Бэкап и Установка  ")
        self.notebook.add(self.tab_clean, text="  🗑 3. Удаление пакетов  ")
        self.notebook.add(self.tab_launch, text="  🚀 4. Быстрый запуск  ")

        self.setup_tab_connect()
        self.setup_tab_apps()
        self.setup_tab_clean()
        self.setup_tab_launch()

    def setup_tab_connect(self):
        usb_card = ttk.Frame(self.tab_connect, style="Card.TFrame")
        usb_card.pack(fill="x", padx=15, pady=(12, 8))

        ttk.Label(usb_card, text="🔌 1. Подключение по USB кабелю (adb shell)", style="Card.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=15, pady=(10, 6))

        usb_row = ttk.Frame(usb_card, style="Card.TFrame")
        usb_row.pack(fill="x", padx=15, pady=(2, 12))

        btn_shell = ttk.Button(usb_row, text="💻 Открыть терминал ADB Shell", style="Accent.TButton", command=self.action_open_shell)
        btn_shell.pack(side="left", padx=(0, 10))
        ToolTip(btn_shell, "Открывает отдельное окно командной строки Windows с запущенной интерактивной оболочкой adb shell для выбранного устройства.")

        btn_tcpip = ttk.Button(usb_row, text="📡 Перевести USB в Wi-Fi (порт 5555)", style="Success.TButton", command=self.action_tcpip_5555)
        btn_tcpip.pack(side="left")
        ToolTip(btn_tcpip, "Переключает устройство, подключённое по USB, в режим приёма ADB-подключений по сети Wi-Fi (порт 5555).")

        wifi_card = ttk.Frame(self.tab_connect, style="Card.TFrame")
        wifi_card.pack(fill="x", padx=15, pady=6)

        ttk.Label(wifi_card, text="📶 2. Подключение по сети (ADB over Wi-Fi)", style="Card.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=15, pady=(10, 6))

        row = ttk.Frame(wifi_card, style="Card.TFrame")
        row.pack(fill="x", padx=15, pady=(2, 12))

        self.ip_entry = tk.Entry(row, bg="#181818", fg="#ffffff", insertbackground="#ffffff", font=("Segoe UI", 10), relief="flat", width=34)
        self.ip_entry.insert(0, "192.168.1.50:5555")
        self.ip_entry.pack(side="left", ipady=5, padx=(0, 10))
        ToolTip(self.ip_entry, "Введите IP-адрес и порт устройства (например, 192.168.1.50:5555).")

        btn_conn_wifi = ttk.Button(row, text="🔗 Подключиться", style="Accent.TButton", command=self.action_connect_wifi)
        btn_conn_wifi.pack(side="left")
        ToolTip(btn_conn_wifi, "Выполняет команду adb connect по указанному IP-адресу и порту.")

        pair_card = ttk.Frame(self.tab_connect, style="Card.TFrame")
        pair_card.pack(fill="x", padx=15, pady=6)

        ttk.Label(pair_card, text="🔐 3. Беспроводное сопряжение Android 11+ (adb pair)", style="Card.TLabel", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=15, pady=(10, 4))
        ttk.Label(pair_card, text="Откройте на телефоне: Для разработчиков → Отладка по Wi-Fi → Подключить устройство с помощью кода", style="Card.TLabel", foreground="#aaaaaa", font=("Segoe UI", 8)).pack(anchor="w", padx=15, pady=(0, 6))

        pair_row = ttk.Frame(pair_card, style="Card.TFrame")
        pair_row.pack(fill="x", padx=15, pady=(2, 12))

        ttk.Label(pair_row, text="IP:Порт:", style="Card.TLabel").pack(side="left", padx=(0, 5))
        self.pair_ip_entry = tk.Entry(pair_row, bg="#181818", fg="#ffffff", insertbackground="#ffffff", font=("Segoe UI", 10), relief="flat", width=22)
        self.pair_ip_entry.insert(0, "192.168.1.50:")
        self.pair_ip_entry.pack(side="left", ipady=5, padx=(0, 12))
        ToolTip(self.pair_ip_entry, "IP-адрес и временный порт из окна сопряжения на Android 11+.")

        ttk.Label(pair_row, text="Код (6 цифр):", style="Card.TLabel").pack(side="left", padx=(0, 5))
        self.pair_code_entry = tk.Entry(pair_row, bg="#181818", fg="#00e676", insertbackground="#ffffff", font=("Segoe UI", 10, "bold"), relief="flat", width=10)
        self.pair_code_entry.pack(side="left", ipady=5, padx=(0, 12))
        ToolTip(self.pair_code_entry, "6-значный код сопряжения с экрана телефона.")

        btn_pair = ttk.Button(pair_row, text="🔑 Выполнить сопряжение", style="Purple.TButton", command=self.action_pair_wifi)
        btn_pair.pack(side="left")
        ToolTip(btn_pair, "Выполняет беспроводное сопряжение (adb pair) для Android 11+.")

    def setup_tab_apps(self):
        drop_zone = tk.Frame(self.tab_apps, bg="#1b2836", highlightbackground="#0078d7", highlightthickness=2)
        drop_zone.pack(fill="x", padx=15, pady=(12, 8))

        tk.Label(drop_zone, text="📥 Перетащите сюда .APK файлы или списки .BAT / .TXT для пакетной установки", bg="#1b2836", fg="#ffffff", font=("Segoe UI", 10, "bold")).pack(pady=(8, 2))
        tk.Label(drop_zone, text=r'Формат строк: adb install -r "Z:\APK\app.apk" (отчёт сохранится рядом со списком)', bg="#1b2836", fg="#8ab4f8", font=("Segoe UI", 8)).pack(pady=(0, 6))

        drop_btns = tk.Frame(drop_zone, bg="#1b2836")
        drop_btns.pack(pady=(0, 8))

        btn_browse_apk = ttk.Button(drop_btns, text="📂 Выбрать APK файлы", style="Accent.TButton", command=self.action_browse_apk_files)
        btn_browse_apk.pack(side="left", padx=4)
        ToolTip(btn_browse_apk, "Открывает диалог выбора одного или нескольких .apk файлов для пакетной установки.")

        btn_browse_list = ttk.Button(drop_btns, text="📄 Загрузить список (.bat / .txt)", style="Purple.TButton", command=self.action_browse_install_list_file)
        btn_browse_list.pack(side="left", padx=4)
        ToolTip(btn_browse_list, "Загружает .bat или .txt со списком путей к .apk и устанавливает их с сохранением отчёта.")

        btn_gen_bat = ttk.Button(drop_btns, text="📝 Создать список .bat из APK", style="Success.TButton", command=self.action_generate_install_bat)
        btn_gen_bat.pack(side="left", padx=4)
        ToolTip(btn_gen_bat, "Создаёт готовый install_list.bat с командами adb install -r из выбранных APK.")

        b_card = ttk.Frame(self.tab_apps, style="Card.TFrame")
        b_card.pack(fill="x", padx=15, pady=5)

        ttk.Label(b_card, text=r"💾 Создать бэкап в C:\adb\backup", style="Card.TLabel", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=15, pady=(8, 6))

        row = ttk.Frame(b_card, style="Card.TFrame")
        row.pack(fill="x", padx=15, pady=(0, 10))

        btn_full_ab = ttk.Button(row, text="🖥 Полный бэкап в 1 клик (с подтверждением на экране)", style="Purple.TButton", command=self.action_full_device_backup)
        btn_full_ab.pack(side="left", padx=(0, 8))
        ToolTip(btn_full_ab, r"Запускает потоковый бэкап (adb backup -apk -shared -all) напрямую в файл .ab в C:\adb\backup после подтверждения на устройстве.")

        btn_bkp_3 = ttk.Button(row, text="📦 Бэкап сторонних APK", style="Accent.TButton", command=lambda: self.action_backup(only_third_party=True))
        btn_bkp_3.pack(side="left", padx=(0, 8))
        ToolTip(btn_bkp_3, r"Извлекает APK сторонних приложений в C:\adb\backup.")

        btn_bkp_all = ttk.Button(row, text="🗄 Бэкап ВСЕХ APK", style="Accent.TButton", command=lambda: self.action_backup(only_third_party=False))
        btn_bkp_all.pack(side="left")
        ToolTip(btn_bkp_all, r"Извлекает APK всех приложений (включая системные) в C:\adb\backup.")

        r_card = ttk.Frame(self.tab_apps, style="Card.TFrame")
        r_card.pack(fill="x", padx=15, pady=5)

        ttk.Label(r_card, text=r"✅ Восстановление всех APK из папки C:\adb\backup (или C:\adb)", style="Card.TLabel", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=15, pady=(8, 6))
        r_btns = ttk.Frame(r_card, style="Card.TFrame")
        r_btns.pack(fill="x", padx=15, pady=(0, 10))

        btn_restore = ttk.Button(r_btns, text="▶ Установить все APK из папки бэкапа", style="Success.TButton", command=self.action_restore)
        btn_restore.pack(side="left", padx=(0, 8))
        ToolTip(btn_restore, r"Устанавливает все одиночные и Split-APK из C:\adb\backup (или C:\adb).")

        btn_restore_ab = ttk.Button(r_btns, text="📂 Восстановить из файла .ab (adb restore)", style="Accent.TButton", command=self.action_restore_ab_file)
        btn_restore_ab.pack(side="left")
        ToolTip(btn_restore_ab, "Восстанавливает данные из выбранного файла .ab через adb restore.")

    def setup_tab_clean(self):
        del_drop_zone = tk.Frame(self.tab_clean, bg="#331c1c", highlightbackground="#c0392b", highlightthickness=2)
        del_drop_zone.pack(fill="x", padx=15, pady=(12, 8))

        tk.Label(del_drop_zone, text="🗑 Перетащите сюда список .BAT / .TXT или укажите файл для пакетного удаления софта", bg="#331c1c", fg="#ffffff", font=("Segoe UI", 10, "bold")).pack(pady=(8, 2))
        tk.Label(del_drop_zone, text="Формат строк: adb shell pm uninstall --user 0 com.example.app или имена пакетов (отчёт в ту же папку)", bg="#331c1c", fg="#f5b7b1", font=("Segoe UI", 8)).pack(pady=(0, 6))

        del_btns = tk.Frame(del_drop_zone, bg="#331c1c")
        del_btns.pack(pady=(0, 8))

        btn_del_list = ttk.Button(del_btns, text="📄 Загрузить список на удаление (.bat / .txt)", style="Danger.TButton", command=self.action_browse_uninstall_list_file)
        btn_del_list.pack(side="left", padx=5)
        ToolTip(btn_del_list, "Загружает .bat или .txt со списком пакетов и удаляет их для пользователя 0 (--user 0).")

        top = ttk.Frame(self.tab_clean, style="Dark.TFrame")
        top.pack(fill="x", padx=15, pady=(6, 8))

        self.search_entry = tk.Entry(top, bg="#121212", fg="#ffffff", insertbackground="#ffffff", font=("Segoe UI", 10), relief="flat", width=36)
        self.search_entry.pack(side="left", ipady=5, padx=(0, 10))
        self.search_entry.bind("<Return>", lambda e: self.action_search_packages())
        ToolTip(self.search_entry, "Фильтр по имени пакета или пустое поле для показа всех пакетов.")

        btn_search = ttk.Button(top, text="🔍 Найти / Показать все", style="Accent.TButton", command=self.action_search_packages)
        btn_search.pack(side="left")
        ToolTip(btn_search, "Запрашивает список пакетов с устройства.")

        canvas_frame = tk.Frame(self.tab_clean, bg="#202020")
        canvas_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        self.clean_canvas = tk.Canvas(canvas_frame, bg="#202020", highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.clean_canvas.yview)
        self.clean_list_inner = ttk.Frame(self.clean_canvas, style="Dark.TFrame")

        self.clean_list_inner.bind("<Configure>", lambda e: self.clean_canvas.configure(scrollregion=self.clean_canvas.bbox("all")))
        self.clean_canvas.create_window((0, 0), window=self.clean_list_inner, anchor="nw")
        self.clean_canvas.configure(yscrollcommand=scrollbar.set)

        self.clean_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def setup_tab_launch(self):
        top = ttk.Frame(self.tab_launch, style="Dark.TFrame")
        top.pack(fill="x", padx=15, pady=(15, 10))

        self.launch_filter_entry = tk.Entry(top, bg="#121212", fg="#ffffff", insertbackground="#ffffff", font=("Segoe UI", 10), relief="flat", width=34)
        self.launch_filter_entry.pack(side="left", ipady=5, padx=(0, 10))
        self.launch_filter_entry.bind("<Return>", lambda e: self.action_load_launch_apps())
        ToolTip(self.launch_filter_entry, "Фильтр по имени пакета для быстрого запуска.")

        btn_load_apps = ttk.Button(top, text="📲 Загрузить список с телефона", style="Accent.TButton", command=self.action_load_launch_apps)
        btn_load_apps.pack(side="right")
        ToolTip(btn_load_apps, "Загружает список приложений для удалённого запуска.")

        canvas_frame = tk.Frame(self.tab_launch, bg="#202020")
        canvas_frame.pack(fill="both", expand=True, padx=15, pady=(0, 10))

        self.launch_canvas = tk.Canvas(canvas_frame, bg="#202020", highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.launch_canvas.yview)
        self.launch_list_inner = ttk.Frame(self.launch_canvas, style="Dark.TFrame")

        self.launch_list_inner.bind("<Configure>", lambda e: self.launch_canvas.configure(scrollregion=self.launch_canvas.bbox("all")))
        self.launch_canvas.create_window((0, 0), window=self.launch_list_inner, anchor="nw")
        self.launch_canvas.configure(yscrollcommand=scrollbar.set)

        self.launch_canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def create_console_area(self):
        console_frame = tk.Frame(self.right_container, bg="#101010", highlightbackground="#2b2b2b", highlightthickness=1)
        console_frame.pack(fill="x", pady=(10, 0))

        header = tk.Frame(console_frame, bg="#161616")
        header.pack(fill="x")
        tk.Label(header, text="ЛОГ ВЫПОЛНЕНИЯ", bg="#161616", fg="#9e9e9e", font=("Segoe UI", 8, "bold")).pack(side="left", padx=8, pady=3)
        btn_clear = tk.Button(
            header,
            text="Очистить",
            bg="#262626",
            fg="#dddddd",
            relief="flat",
            font=("Segoe UI", 8),
            padx=8,
            cursor="hand2",
            command=self.clear_console,
        )
        btn_clear.pack(side="right", padx=6, pady=2)
        ToolTip(btn_clear, "Очищает окно журнала выполнения.")

        body = tk.Frame(console_frame, bg="#101010")
        body.pack(fill="both", expand=True)

        v_scroll = ttk.Scrollbar(body, orient="vertical")
        h_scroll = ttk.Scrollbar(body, orient="horizontal")

        self.console = tk.Text(
            body,
            height=8,
            bg="#101010",
            fg="#00e676",
            font=("Consolas", 9),
            relief="flat",
            wrap="none",
            state="disabled",
            yscrollcommand=v_scroll.set,
            xscrollcommand=h_scroll.set,
        )
        v_scroll.config(command=self.console.yview)
        h_scroll.config(command=self.console.xview)

        self.console.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")

        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

    def clear_console(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def log(self, text):
        def _append():
            self.console.configure(state="normal")
            self.console.insert("end", f"> {text}\n")
            self.console.see("end")
            self.console.configure(state="disabled")
        self.after(0, _append)

    # ================= DRAG & DROP, СПИСКИ УСТАНОВКИ И УДАЛЕНИЯ =================

    def read_text_file_auto_encoding(self, filepath):
        for enc in ("utf-8-sig", "utf-8", "cp1251", "cp866", "utf-16"):
            try:
                with open(filepath, "r", encoding=enc) as f:
                    return f.read()
            except Exception:
                continue
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    def handle_dropped_files(self, file_list):
        current_tab_id = self.notebook.select()
        is_clean_tab = (current_tab_id == str(self.tab_clean))

        if is_clean_tab:
            for path in file_list:
                ext = os.path.splitext(path)[1].lower()
                if ext in (".bat", ".cmd", ".txt"):
                    self.process_uninstall_list_file(path)
                else:
                    self.log(f"[!] На вкладке удаления поддерживаются только списки .bat / .txt: {os.path.basename(path)}")
        else:
            self.notebook.select(self.tab_apps)
            apk_queue = []
            list_source = None

            for path in file_list:
                ext = os.path.splitext(path)[1].lower()
                if ext == ".apk":
                    apk_queue.append(path)
                    if not list_source:
                        list_source = path
                elif ext in (".bat", ".cmd", ".txt"):
                    list_source = path
                    self.log(f"Чтение списка установки из файла: {os.path.basename(path)}...")
                    content = self.read_text_file_auto_encoding(path)
                    parsed = parse_apk_paths_from_text(content)
                    self.log(f"Найдено путей к APK в файле: {len(parsed)}")
                    apk_queue.extend(parsed)
                else:
                    self.log(f"[!] Пропущен неподдерживаемый файл: {os.path.basename(path)}")

            if apk_queue:
                self.install_apk_queue(apk_queue, source_file=list_source)

    def action_browse_apk_files(self):
        files = filedialog.askopenfilenames(
            title="Выберите APK файлы для установки",
            filetypes=[("Android Package (*.apk)", "*.apk"), ("Все файлы", "*.*")],
        )
        if files:
            self.install_apk_queue(list(files), source_file=files[0])

    def action_browse_install_list_file(self):
        filepath = filedialog.askopenfilename(
            title="Выберите файл со списком путей для УСТАНОВКИ (.bat / .txt)",
            filetypes=[("Списки установки (*.bat;*.cmd;*.txt)", "*.bat;*.cmd;*.txt"), ("Все файлы", "*.*")],
        )
        if filepath:
            self.handle_dropped_files([filepath])

    def action_generate_install_bat(self):
        files = filedialog.askopenfilenames(
            title="Выберите APK файлы для создания готового списка .bat",
            filetypes=[("Android Package (*.apk)", "*.apk"), ("Все файлы", "*.*")],
        )
        if not files:
            return
        save_path = filedialog.asksaveasfilename(
            title="Сохранить список установки как...",
            defaultextension=".bat",
            initialdir=os.path.dirname(files[0]),
            initialfile="install_list.bat",
            filetypes=[("Batch файл (*.bat)", "*.bat"), ("Текстовый файл (*.txt)", "*.txt")],
        )
        if not save_path:
            return
        try:
            with open(save_path, "w", encoding="utf-8") as f:
                for p in files:
                    norm_p = os.path.normpath(p)
                    f.write(f'adb install -r "{norm_p}"\n')
            self.log(f"[+] Список на {len(files)} APK сохранён: {save_path}")
        except Exception as e:
            self.log(f"[ОШИБКА] Не удалось сохранить список: {e}")

    def action_browse_uninstall_list_file(self):
        filepath = filedialog.askopenfilename(
            title="Выберите файл со списком пакетов для УДАЛЕНИЯ (.bat / .txt)",
            filetypes=[("Списки удаления (*.bat;*.cmd;*.txt)", "*.bat;*.cmd;*.txt"), ("Все файлы", "*.*")],
        )
        if filepath:
            self.process_uninstall_list_file(filepath)

    def process_uninstall_list_file(self, filepath):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано! Выберите телефон в списке слева и повторите.")
            return

        self.log(f"Чтение списка удаления из файла: {os.path.basename(filepath)}...")
        content = self.read_text_file_auto_encoding(filepath)
        packages = parse_uninstall_packages_from_text(content)

        if not packages:
            self.log("[!] В файле не найдено ни одного имени пакета (например, com.example.app).")
            return

        self.log(f"Найдено пакетов для удаления: {len(packages)}")
        if not messagebox.askyesno(
            "Пакетное удаление софта",
            f"Найдено пакетов: {len(packages)} из файла {os.path.basename(filepath)}.\n\nНачать удаление для пользователя 0 (--user 0) на устройстве {serial}?",
        ):
            self.log("Пакетное удаление отменено пользователем.")
            return

        def _worker():
            total = len(packages)
            ok_count = 0
            err_count = 0
            report_lines = []

            self.log(f"=== Запуск пакетного удаления ({total} шт.) на {serial} ===")
            for idx, pkg in enumerate(packages, 1):
                self.log(f"[{idx}/{total}] Удаление: {pkg}...")
                ok, out = self.run_adb(["shell", "pm", "uninstall", "--user", "0", pkg], device_serial=serial, timeout=30)
                if ok and "success" in out.lower():
                    msg = f"[{idx}/{total}] [УСПЕШНО] {pkg}"
                    self.log(f"    [+] Удалён: {pkg}")
                    ok_count += 1
                else:
                    msg = f"[{idx}/{total}] [ОШИБКА / НЕ НАЙДЕН] {pkg} -> {out}"
                    self.log(f"    [!] {pkg}: {out}")
                    err_count += 1
                report_lines.append(msg)

            summary = f"Итого: всего {total}, успешно удалено {ok_count}, ошибок/отсутствует {err_count}."
            report_lines.append("")
            report_lines.append(summary)
            self.log(f"=== Удаление завершено. {summary} ===")
            self.write_report_to_source_dir(filepath, "Отчёт по пакетному удалению", report_lines)

        threading.Thread(target=_worker, daemon=True).start()

    def install_apk_queue(self, apk_paths, source_file=None):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано! Выберите телефон в списке слева и повторите.")
            return

        def _worker():
            total = len(apk_paths)
            self.log(f"=== Запуск пакетной установки ({total} шт.) на {serial} ===")
            ok_count = 0
            err_count = 0
            report_lines = []

            for idx, apk_path in enumerate(apk_paths, 1):
                fname = os.path.basename(apk_path)
                if not os.path.isfile(apk_path):
                    msg = f"[{idx}/{total}] [ФАЙЛ НЕ НАЙДЕН] {apk_path}"
                    self.log(msg)
                    report_lines.append(msg)
                    err_count += 1
                    continue

                self.log(f"[{idx}/{total}] Установка: {fname}...")
                ok, out = self.run_adb(["install", "-r", apk_path], device_serial=serial, timeout=180)
                if ok and "success" in out.lower():
                    msg = f"[{idx}/{total}] [УСПЕШНО] {apk_path}"
                    self.log(f"    [+] Успешно: {fname}")
                    ok_count += 1
                else:
                    msg = f"[{idx}/{total}] [ОШИБКА] {apk_path} -> {out}"
                    self.log(f"    [!] Ошибка установки {fname}: {out}")
                    err_count += 1
                report_lines.append(msg)

            summary = f"Итого: всего {total}, установлено {ok_count}, ошибок {err_count}."
            report_lines.append("")
            report_lines.append(summary)
            self.log(f"=== Установка завершена. {summary} ===")
            self.write_report_to_source_dir(source_file, "Отчёт по пакетной установке APK", report_lines)

        threading.Thread(target=_worker, daemon=True).start()

    # ================= ПОЛНЫЙ ПОТОКОВЫЙ БЭКАП В 1 КЛИК (ADB BACKUP) =================

    def action_full_device_backup(self):
        adb = self.get_adb_path()
        serial = self.get_selected_serial()
        if not adb:
            self.log("[!] adb.exe не найден! Нажмите 'Скачать утилиты ADB'.")
            return
        if not serial:
            self.log("[!] Устройство не выбрано! Подключите телефон и выберите его слева.")
            return

        os.makedirs(BACKUP_DIR, exist_ok=True)
        safe_serial = re.sub(r"[^a-zA-Z0-9_-]", "_", serial)
        ts = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        default_name = f"full_backup_{safe_serial}_{ts}.ab"

        save_path = filedialog.asksaveasfilename(
            title="Куда сохранить полный бэкап устройства (.ab)",
            initialdir=BACKUP_DIR,
            initialfile=default_name,
            defaultextension=".ab",
            filetypes=[("Android Backup (*.ab)", "*.ab"), ("Все файлы", "*.*")],
        )
        if not save_path:
            self.log("Полный бэкап отменён пользователем.")
            return

        messagebox.showinfo(
            "Подтвердите бэкап на устройстве",
            "Сейчас на экране телефона/планшета появится запрос резервного копирования.\n\n"
            "1. Разблокируйте экран устройства.\n"
            "2. При необходимости введите пароль шифрования.\n"
            "3. Нажмите «Создать резервную копию данных» (Back up my data).\n\n"
            f"Данные будут напрямую сохраняться в:\n{save_path}",
        )

        def _worker():
            self.log(f"=== Запуск полного бэкапа ({serial}) -> {save_path} ===")
            self.log("Ожидание подтверждения на экране устройства... Не отключайте кабель.")
            cmd = [adb, "-s", serial, "backup", "-apk", "-shared", "-all", "-f", save_path]
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
                out = (res.stdout + "\n" + res.stderr).strip()
                if out:
                    self.log(out)

                if os.path.isfile(save_path):
                    size_bytes = os.path.getsize(save_path)
                    size_mb = size_bytes / (1024 * 1024)
                    if size_bytes > 1024:
                        self.log(f"[+] Полный бэкап завершён! Файл: {save_path} ({size_mb:.2f} МБ)")
                    else:
                        self.log(
                            f"[!] Файл создан, но его размер очень мал ({size_bytes} байт). "
                            "Возможно, операция была отменена на устройстве или версия Android ограничивает adb backup."
                        )
                else:
                    self.log("[!] Файл бэкапа не был создан.")
            except Exception as e:
                self.log(f"[ОШИБКА] Сбой при выполнении полного бэкапа: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def action_restore_ab_file(self):
        adb = self.get_adb_path()
        serial = self.get_selected_serial()
        if not adb:
            self.log("[!] adb.exe не найден! Нажмите 'Скачать утилиты ADB'.")
            return
        if not serial:
            self.log("[!] Устройство не выбрано!")
            return

        ab_path = filedialog.askopenfilename(
            title="Выберите файл резервной копии (.ab)",
            initialdir=BACKUP_DIR if os.path.isdir(BACKUP_DIR) else DEFAULT_ADB_DIR,
            filetypes=[("Android Backup (*.ab)", "*.ab"), ("Все файлы", "*.*")],
        )
        if not ab_path:
            return

        messagebox.showinfo(
            "Подтвердите восстановление на устройстве",
            "Разблокируйте телефон и подтвердите восстановление данных на экране устройства.\n\n"
            f"Файл: {ab_path}",
        )

        def _worker():
            self.log(f"=== Запуск восстановления из {ab_path} на {serial} ===")
            cmd = [adb, "-s", serial, "restore", ab_path]
            try:
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                )
                out = (res.stdout + "\n" + res.stderr).strip()
                if out:
                    self.log(out)
                self.log("[+] Команда adb restore завершена.")
            except Exception as e:
                self.log(f"[ОШИБКА] Сбой при восстановлении .ab: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    # ================= СТАНДАРТНЫЕ ФУНКЦИИ ADB =================

    def refresh_adb_status_and_devices(self):
        def _worker():
            adb = self.get_adb_path()
            if not adb:
                self.after(0, lambda: self.adb_status_lbl.config(text="● ADB: Не найден", fg="#e74c3c"))
                self.after(0, lambda: self.device_combo.config(values=["Установите ADB (кнопка внизу)"]))
                self.after(0, lambda: self.device_combo.current(0))
                self.log("ADB не найден. Нажмите 'Скачать утилиты ADB' в левом нижнем углу.")
                return

            self.after(0, lambda: self.adb_status_lbl.config(text="● ADB: Готов к работе", fg="#2ecc71"))

            ok, out = self.run_adb(["devices", "-l"])
            if not ok:
                self.log(f"Ошибка опроса устройств: {out}")
                return

            new_map = {}
            has_offline = False

            for line in out.splitlines()[1:]:
                line = line.strip()
                if not line:
                    continue
                parts = line.split()
                if len(parts) < 2:
                    continue
                serial = parts[0]
                state = parts[1]

                if state == "offline":
                    has_offline = True
                    label = f"[OFFLINE] {serial}"
                elif state == "unauthorized":
                    label = f"[НЕТ ДОСТУПА] {serial}"
                elif state == "device":
                    model = ""
                    for p in parts[2:]:
                        if p.startswith("model:"):
                            model = p.split(":", 1)[1]
                            break
                    conn_type = "Wi-Fi" if ":" in serial else "USB"
                    label = f"{model} ({serial}) [{conn_type}]" if model else f"{serial} [{conn_type}]"
                else:
                    label = f"[{state}] {serial}"

                new_map[label] = serial

            if has_offline:
                self.log("[!] Обнаружена зависшая сессия offline. Рекомендуется нажать 'Сброс сессий (Fix Offline)'.")

            self.devices_map = new_map
            values = list(new_map.keys()) if new_map else ["Нет активных устройств"]

            def _update_ui():
                current = self.device_combo.get()
                self.device_combo.config(values=values)
                if current in values:
                    self.device_combo.set(current)
                else:
                    self.device_combo.current(0)

            self.after(0, _update_ui)
            self.log(f"Найдено соединений: {len(new_map)}")

        threading.Thread(target=_worker, daemon=True).start()

    def action_fix_offline(self):
        def _worker():
            self.log("Выполняется принудительный сброс зависших сессий ADB...")
            adb = self.get_adb_path()
            if adb:
                self.run_adb(["disconnect"])
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/IM", "adb.exe"], capture_output=True, creationflags=CREATE_NO_WINDOW)
            if adb:
                self.run_adb(["start-server"])
            self.log("Сервер ADB перезапущен.")
            self.refresh_adb_status_and_devices()

        threading.Thread(target=_worker, daemon=True).start()

    def action_open_shell(self):
        adb = self.get_adb_path()
        serial = self.get_selected_serial()
        if not adb or not serial:
            self.log("[!] Выберите активное устройство в списке слева.")
            return
        self.log(f"Запуск интерактивного ADB Shell для {serial}...")
        subprocess.Popen(["cmd.exe", "/k", adb, "-s", serial, "shell"])

    def action_connect_wifi(self):
        ip = self.ip_entry.get().strip()
        if not ip:
            return
        if ":" not in ip:
            ip = f"{ip}:5555"

        def _worker():
            self.log(f"Подключение по Wi-Fi к {ip}...")
            ok, out = self.run_adb(["connect", ip], timeout=10)
            self.log(out)
            if "offline" in out.lower() or "failed" in out.lower():
                self.log("[!] Проблема с сессией, пробуем сбросить и переподключиться...")
                self.run_adb(["disconnect", ip])
                ok2, out2 = self.run_adb(["connect", ip], timeout=10)
                self.log(out2)
            self.refresh_adb_status_and_devices()

        threading.Thread(target=_worker, daemon=True).start()

    def action_pair_wifi(self):
        pair_addr = self.pair_ip_entry.get().strip()
        pair_code = self.pair_code_entry.get().strip()

        if not pair_addr or ":" not in pair_addr or not pair_code:
            self.log("[!] Укажите корректный IP:Порт сопряжения и 6-значный код.")
            return

        def _worker():
            self.log(f"Выполняется сопряжение с {pair_addr} (код: {pair_code})...")
            ok, out = self.run_adb(["pair", pair_addr, pair_code], timeout=15)
            self.log(out)
            if "successfully paired" in out.lower():
                self.log("[+] Устройство успешно сопряжено! Теперь введите основной порт подключения выше и нажмите 'Подключиться'.")
                host_ip = pair_addr.split(":")[0]
                self.after(0, lambda: self.ip_entry.delete(0, "end"))
                self.after(0, lambda: self.ip_entry.insert(0, f"{host_ip}:"))
            self.refresh_adb_status_and_devices()

        threading.Thread(target=_worker, daemon=True).start()

    def action_tcpip_5555(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Сначала подключите телефон по USB кабелю.")
            return

        def _worker():
            self.log(f"Перевод {serial} в режим Wi-Fi (порт 5555)...")
            ok, out = self.run_adb(["tcpip", "5555"], device_serial=serial)
            self.log(out)
            self.refresh_adb_status_and_devices()

        threading.Thread(target=_worker, daemon=True).start()

    def action_reboot(self, mode_args, title):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано.")
            return

        def _worker():
            self.log(f"Отправка команды '{title}' на {serial}...")
            ok, out = self.run_adb(["reboot"] + mode_args, device_serial=serial)
            self.log(out if out else "Команда перезагрузки отправлена.")

        threading.Thread(target=_worker, daemon=True).start()

    def action_download_adb(self):
        def _worker():
            os.makedirs(DEFAULT_ADB_DIR, exist_ok=True)
            zip_path = os.path.join(DEFAULT_ADB_DIR, "platform-tools.zip")
            self.log(f"Скачивание чистых утилит ADB в {DEFAULT_ADB_DIR}...")
            try:
                urllib.request.urlretrieve(PLATFORM_TOOLS_URL, zip_path)
                self.log("Распаковка архива...")
                with zipfile.ZipFile(zip_path, "r") as zf:
                    for member in zf.namelist():
                        if member.startswith("platform-tools/") and not member.endswith("/"):
                            rel_path = member[len("platform-tools/"):]
                            target_path = os.path.join(DEFAULT_ADB_DIR, rel_path)
                            os.makedirs(os.path.dirname(target_path), exist_ok=True)
                            with zf.open(member) as src, open(target_path, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                os.remove(zip_path)
                self.log(f"[+] Утилиты ADB успешно распакованы в {DEFAULT_ADB_DIR}!")
                self.refresh_adb_status_and_devices()
            except Exception as e:
                self.log(f"[ОШИБКА] Не удалось скачать ADB: {e}")

        threading.Thread(target=_worker, daemon=True).start()

    def action_backup(self, only_third_party=True):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано.")
            return

        def _worker():
            os.makedirs(BACKUP_DIR, exist_ok=True)
            flag = ["-3"] if only_third_party else []
            self.log("Получение списка пакетов для бэкапа...")
            ok, out = self.run_adb(["shell", "pm", "list", "packages"] + flag, device_serial=serial)
            if not ok:
                self.log(f"Ошибка: {out}")
                return

            pkgs = [line.replace("package:", "").strip() for line in out.splitlines() if line.startswith("package:")]
            self.log(f"Найдено пакетов: {len(pkgs)}. Сохранение в {BACKUP_DIR}...")

            for idx, pkg in enumerate(pkgs, 1):
                ok_p, paths_out = self.run_adb(["shell", "pm", "path", pkg], device_serial=serial)
                if not ok_p:
                    continue
                pkg_dir = os.path.join(BACKUP_DIR, pkg)
                os.makedirs(pkg_dir, exist_ok=True)
                for p_line in paths_out.splitlines():
                    if p_line.startswith("package:"):
                        remote_apk = p_line.replace("package:", "").strip()
                        self.run_adb(["pull", remote_apk, pkg_dir], device_serial=serial, timeout=60)
                if idx % 5 == 0 or idx == len(pkgs):
                    self.log(f"Прогресс бэкапа: {idx}/{len(pkgs)}")

            self.log(f"[+] Бэкап завершён! Файлы в {BACKUP_DIR}")

        threading.Thread(target=_worker, daemon=True).start()

    def action_restore(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано.")
            return

        def _worker():
            search_dir = BACKUP_DIR if os.path.isdir(BACKUP_DIR) else DEFAULT_ADB_DIR
            if not os.path.isdir(search_dir):
                self.log(f"[!] Папка {search_dir} не найдена.")
                return

            self.log(f"Поиск APK в {search_dir} для установки на {serial}...")
            count = 0

            for fname in os.listdir(search_dir):
                fpath = os.path.join(search_dir, fname)
                if os.path.isfile(fpath) and fname.lower().endswith(".apk"):
                    self.log(f"Установка {fname}...")
                    ok, out = self.run_adb(["install", "-r", fpath], device_serial=serial, timeout=120)
                    self.log(out)
                    count += 1
                elif os.path.isdir(fpath):
                    apks = [os.path.join(fpath, f) for f in os.listdir(fpath) if f.lower().endswith(".apk")]
                    if len(apks) == 1:
                        self.log(f"Восстановление {fname}...")
                        ok, out = self.run_adb(["install", "-r", apks[0]], device_serial=serial, timeout=120)
                        self.log(out)
                        count += 1
                    elif len(apks) > 1:
                        self.log(f"Восстановление Split-APK {fname} ({len(apks)} файлов)...")
                        ok, out = self.run_adb(["install-multiple", "-r"] + apks, device_serial=serial, timeout=180)
                        self.log(out)
                        count += 1

            self.log(f"[+] Установка завершена. Обработано пакетов: {count}")

        threading.Thread(target=_worker, daemon=True).start()

    def action_search_packages(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано.")
            return
        query = self.search_entry.get().strip().lower()

        def _worker():
            self.log("Загрузка списка пакетов с устройства...")
            ok, out = self.run_adb(["shell", "pm", "list", "packages"], device_serial=serial)
            if not ok:
                self.log(f"Ошибка: {out}")
                return

            pkgs = sorted([line.replace("package:", "").strip() for line in out.splitlines() if line.startswith("package:")])
            if query:
                pkgs = [p for p in pkgs if query in p.lower()]

            def _render():
                for w in self.clean_list_inner.winfo_children():
                    w.destroy()
                for pkg in pkgs[:150]:
                    item = ttk.Frame(self.clean_list_inner, style="Card.TFrame")
                    item.pack(fill="x", pady=2, padx=2)
                    ttk.Label(item, text=pkg, style="Card.TLabel", width=52).pack(side="left", padx=10, pady=6)
                    b_del = ttk.Button(
                        item,
                        text="🗑 Удалить",
                        style="Danger.TButton",
                        command=lambda p=pkg: self.action_uninstall_pkg(p),
                    )
                    b_del.pack(side="right", padx=8, pady=4)
                    ToolTip(b_del, f"Удаляет пакет {pkg} для текущего пользователя (--user 0) после подтверждения.")
                self.log(f"Отображено пакетов: {min(len(pkgs), 150)} из {len(pkgs)}")

            self.after(0, _render)

        threading.Thread(target=_worker, daemon=True).start()

    def action_uninstall_pkg(self, pkg):
        serial = self.get_selected_serial()
        if not serial:
            return
        if not messagebox.askyesno("Подтверждение", f"Удалить пакет {pkg} для текущего пользователя (--user 0)?"):
            return

        def _worker():
            self.log(f"Удаление {pkg}...")
            ok, out = self.run_adb(["shell", "pm", "uninstall", "--user", "0", pkg], device_serial=serial)
            self.log(f"{pkg}: {out}")
            self.action_search_packages()

        threading.Thread(target=_worker, daemon=True).start()

    def action_load_launch_apps(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("[!] Устройство не выбрано.")
            return
        flt = self.launch_filter_entry.get().strip().lower()

        def _worker():
            self.log("Загрузка установленных приложений для быстрого запуска...")
            ok, out = self.run_adb(["shell", "pm", "list", "packages", "-3"], device_serial=serial)
            if not ok:
                self.log(f"Ошибка: {out}")
                return

            pkgs = sorted([line.replace("package:", "").strip() for line in out.splitlines() if line.startswith("package:")])
            base_apps = ["com.android.settings", "com.android.chrome", "com.android.vending"]
            for b in base_apps:
                if b not in pkgs:
                    pkgs.insert(0, b)

            if flt:
                pkgs = [p for p in pkgs if flt in p.lower()]

            def _render():
                for w in self.launch_list_inner.winfo_children():
                    w.destroy()
                for pkg in pkgs[:120]:
                    card = ttk.Frame(self.launch_list_inner, style="Card.TFrame")
                    card.pack(fill="x", pady=2, padx=2)
                    ttk.Label(card, text=pkg, style="Card.TLabel", width=50).pack(side="left", padx=10, pady=6)
                    b_run = ttk.Button(
                        card,
                        text="▶ Запустить",
                        style="Accent.TButton",
                        command=lambda p=pkg: self.action_launch_app(p),
                    )
                    b_run.pack(side="right", padx=8, pady=4)
                    ToolTip(b_run, f"Запускает приложение {pkg} на экране подключённого устройства.")
                self.log(f"Загружено приложений для запуска: {len(pkgs)}")

            self.after(0, _render)

        threading.Thread(target=_worker, daemon=True).start()

    def action_launch_app(self, pkg):
        serial = self.get_selected_serial()
        if not serial:
            return

        def _worker():
            self.log(f"Запуск {pkg} на экране устройства...")
            ok, out = self.run_adb(["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"], device_serial=serial)
            if "Events injected: 1" in out:
                self.log(f"[+] Приложение {pkg} запущено.")
            else:
                self.log(f"Ответ ADB: {out}")

        threading.Thread(target=_worker, daemon=True).start()


if __name__ == "__main__":
    app = SADBFullApp()
    app.mainloop()
