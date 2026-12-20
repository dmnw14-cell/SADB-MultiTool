# -*- coding: utf-8 -*-
import os
import sys
import re
import glob
import shutil
import zipfile
import platform
import subprocess
import threading
import urllib.request
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_VERSION = "V5.3"
BUILD_NUMBER = "Build 3"
IS_WINDOWS = platform.system() == "Windows"


def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_resource_path(filename):
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass_path = os.path.join(sys._MEIPASS, filename)
        if os.path.exists(meipass_path):
            return meipass_path
    return os.path.join(get_app_dir(), filename)


def get_default_adb_dir():
    if IS_WINDOWS:
        return r"C:\adb"
    return os.path.join(os.path.expanduser("~"), "adb")


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tipwindow = None
        self.widget.bind("<Enter>", self.show_tip)
        self.widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tipwindow or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tipwindow = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(
            tw,
            text=self.text,
            justify="left",
            background="#2c3e50",
            foreground="#ecf0f1",
            relief="solid",
            borderwidth=1,
            font=("Segoe UI" if IS_WINDOWS else "Sans", 9),
            padx=8,
            pady=4,
        )
        label.pack()

    def hide_tip(self, event=None):
        tw = self.tipwindow
        self.tipwindow = None
        if tw:
            tw.destroy()


def open_folder_crossplatform(path):
    os.makedirs(path, exist_ok=True)
    if IS_WINDOWS:
        os.startfile(path)
    elif platform.system() == "Darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_terminal_with_command(cmd_list):
    if IS_WINDOWS:
        cmd_str = subprocess.list2cmdline(cmd_list)
        subprocess.Popen(f'start "ADB Shell" cmd /k {cmd_str}', shell=True)
    elif platform.system() == "Darwin":
        cmd_str = " ".join(f'"{c}"' if " " in c else c for c in cmd_list)
        subprocess.Popen(["osascript", "-e", f'tell app "Terminal" to do script "{cmd_str}"'])
    else:
        terminals = [
            ["x-terminal-emulator", "-e"],
            ["gnome-terminal", "--"],
            ["konsole", "-e"],
            ["xfce4-terminal", "-e"],
            ["mate-terminal", "-e"],
            ["lxterminal", "-e"],
            ["xterm", "-e"],
        ]
        for term in terminals:
            if shutil.which(term[0]):
                subprocess.Popen(term + cmd_list)
                return
        raise RuntimeError("Не найден эмулятор терминала в системе Linux.")


class SADBFullApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"SADB МУЛЬТИ-ИНСТРУМЕНТ {APP_VERSION} ({BUILD_NUMBER})")
        self.geometry("980x680")
        self.minsize(900, 620)
        self.configure(bg="#18181b")

        self.adb_base_dir = get_default_adb_dir()
        self.backup_dir = os.path.join(self.adb_base_dir, "backup")
        os.makedirs(self.backup_dir, exist_ok=True)

        self.device_map = {}
        self.all_launch_packages = []

        self.apply_window_icon()
        self.setup_styles()
        self.build_ui()
        self.setup_drag_and_drop()

        self.log(f"Запущен SADB МУЛЬТИ-ИНСТРУМЕНТ {APP_VERSION} ({BUILD_NUMBER}) [{platform.system()}]")
        self.log(f"Рабочая папка бэкапов: {self.backup_dir}")
        self.after(300, self.refresh_connections)

    def apply_window_icon(self):
        ico_path = get_resource_path("ecco.ico")
        png_path = get_resource_path("ecco.png")

        if IS_WINDOWS and not os.path.exists(ico_path) and os.path.exists(png_path):
            try:
                from PIL import Image
                img = Image.open(png_path)
                img.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
            except Exception:
                pass

        if IS_WINDOWS and os.path.exists(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        if os.path.exists(png_path):
            try:
                self._icon_img = tk.PhotoImage(file=png_path)
                self.iconphoto(True, self._icon_img)
            except Exception:
                try:
                    from PIL import Image, ImageTk
                    pil_img = Image.open(png_path)
                    self._icon_img = ImageTk.PhotoImage(pil_img)
                    self.iconphoto(True, self._icon_img)
                except Exception:
                    pass

    def setup_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        font_family = "Segoe UI" if IS_WINDOWS else "Sans"

        style.configure("TFrame", background="#18181b")
        style.configure("Sidebar.TFrame", background="#121215")
        style.configure("Card.TFrame", background="#222226", relief="flat")
        style.configure("TLabel", background="#18181b", foreground="#f4f4f5", font=(font_family, 10))
        style.configure("Sidebar.TLabel", background="#121215", foreground="#f4f4f5", font=(font_family, 10))
        style.configure("Card.TLabel", background="#222226", foreground="#f4f4f5", font=(font_family, 10))
        style.configure("Header.TLabel", background="#121215", foreground="#38bdf8", font=(font_family, 15, "bold"))
        style.configure("Sub.TLabel", background="#121215", foreground="#a1a1aa", font=(font_family, 9))

        style.configure("TNotebook", background="#18181b", borderwidth=0)
        style.configure("TNotebook.Tab", background="#27272a", foreground="#d4d4d8", padding=[14, 7], font=(font_family, 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", "#0284c7")], foreground=[("selected", "#ffffff")])

        style.configure("Accent.TButton", background="#0284c7", foreground="#ffffff", font=(font_family, 10, "bold"), padding=6)
        style.map("Accent.TButton", background=[("active", "#0369a1")])

        style.configure("Success.TButton", background="#16a34a", foreground="#ffffff", font=(font_family, 10, "bold"), padding=6)
        style.map("Success.TButton", background=[("active", "#15803d")])

        style.configure("Warn.TButton", background="#d97706", foreground="#ffffff", font=(font_family, 10, "bold"), padding=6)
        style.map("Warn.TButton", background=[("active", "#b45309")])

        style.configure("Danger.TButton", background="#dc2626", foreground="#ffffff", font=(font_family, 10, "bold"), padding=6)
        style.map("Danger.TButton", background=[("active", "#b91c1c")])

        style.configure("Dark.TButton", background="#27272a", foreground="#f4f4f5", font=(font_family, 9), padding=6)
        style.map("Dark.TButton", background=[("active", "#3f3f46")])

    def get_adb_bin(self):
        exe_name = "adb.exe" if IS_WINDOWS else "adb"
        candidates = [
            get_resource_path(exe_name),
            os.path.join(get_app_dir(), exe_name),
            os.path.join(self.adb_base_dir, exe_name),
        ]
        for c in candidates:
            if os.path.isfile(c):
                return c
        sys_adb = shutil.which(exe_name)
        return sys_adb

    def run_adb(self, args, timeout=60):
        adb = self.get_adb_bin()
        if not adb:
            return -1, "", "adb не найден! Нажмите 'Скачать утилиты ADB' в левой панели."
        cmd = [adb] + args
        startupinfo = None
        creationflags = 0
        if IS_WINDOWS:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            creationflags = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                startupinfo=startupinfo,
                creationflags=creationflags,
            )
            return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
        except subprocess.TimeoutExpired:
            return -2, "", "Тайм-аут выполнения команды ADB."
        except Exception as e:
            return -3, "", str(e)

    def get_selected_serial(self):
        label = self.device_var.get()
        return self.device_map.get(label)

    def build_ui(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # Боковая панель
        sidebar = ttk.Frame(self, style="Sidebar.TFrame", width=265)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        sidebar.grid_propagate(False)

        ttk.Label(sidebar, text="SADB TOOL", style="Header.TLabel").pack(pady=(18, 2), padx=16, anchor="w")
        ttk.Label(sidebar, text=f"{APP_VERSION} ({BUILD_NUMBER}) • {platform.system()}", style="Sub.TLabel").pack(pady=(0, 14), padx=16, anchor="w")

        self.adb_status_lbl = ttk.Label(sidebar, text="● ADB: Проверка...", style="Sidebar.TLabel", foreground="#facc15")
        self.adb_status_lbl.pack(padx=16, pady=(0, 6), anchor="w")

        self.device_var = tk.StringVar(value="Нет подключенных устройств")
        self.device_combo = ttk.Combobox(sidebar, textvariable=self.device_var, state="readonly", width=32)
        self.device_combo.pack(padx=16, pady=(0, 8), fill="x")
        ToolTip(self.device_combo, "Выберите активное Android-устройство (USB или Wi-Fi) для работы")

        btn_refresh = ttk.Button(sidebar, text="↻ Обновить соединения", style="Accent.TButton", command=self.refresh_connections)
        btn_refresh.pack(padx=16, pady=4, fill="x")
        ToolTip(btn_refresh, "Просканировать все подключенные по USB и Wi-Fi устройства")

        btn_fix = ttk.Button(sidebar, text="⚡ Сброс сессий (Fix Offline)", style="Warn.TButton", command=self.fix_offline_sessions)
        btn_fix.pack(padx=16, pady=4, fill="x")
        ToolTip(btn_fix, "Принудительно завершить зависший процесс ADB и перезапустить сервер")

        ttk.Label(sidebar, text="БЫСТРАЯ ПЕРЕЗАГРУЗКА", style="Sub.TLabel").pack(padx=16, pady=(18, 6), anchor="w")

        for text, mode, tip in [
            ("🔄 Обычная перезагрузка", "system", "Перезагрузить смартфон в обычную систему Android"),
            ("🛠 Режим Recovery", "recovery", "Перезагрузить устройство в меню восстановления (Recovery)"),
            ("⚙ Bootloader / Fastboot", "bootloader", "Перезагрузить устройство в режим загрузчика (Fastboot)"),
        ]:
            b = ttk.Button(sidebar, text=text, style="Dark.TButton", command=lambda m=mode: self.reboot_device(m))
            b.pack(padx=16, pady=3, fill="x")
            ToolTip(b, tip)

        btn_open_dir = ttk.Button(sidebar, text="📂 Открыть папку бэкапа", style="Dark.TButton", command=lambda: open_folder_crossplatform(self.backup_dir))
        btn_open_dir.pack(side="bottom", padx=16, pady=(4, 16), fill="x")
        ToolTip(btn_open_dir, f"Открыть папку {self.backup_dir} в проводнике")

        btn_dl_adb = ttk.Button(sidebar, text="⬇ Скачать чистые утилиты ADB", style="Success.TButton", command=self.download_platform_tools)
        btn_dl_adb.pack(side="bottom", padx=16, pady=4, fill="x")
        ToolTip(btn_dl_adb, "Скачать официальные Android Platform-Tools от Google для вашей ОС")

        # Вкладки
        self.notebook = ttk.Notebook(self)
        self.notebook.grid(row=0, column=1, padx=16, pady=(14, 8), sticky="nsew")

        self.tab_conn = ttk.Frame(self.notebook)
        self.tab_apps = ttk.Frame(self.notebook)
        self.tab_clean = ttk.Frame(self.notebook)
        self.tab_launch = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_conn, text="🔌 1. Подключение")
        self.notebook.add(self.tab_apps, text="📦 2. Бэкап и Установка")
        self.notebook.add(self.tab_clean, text="🗑 3. Удаление пакетов")
        self.notebook.add(self.tab_launch, text="🚀 4. Быстрый запуск")

        self.build_tab_connect()
        self.build_tab_apps()
        self.build_tab_clean()
        self.build_tab_launch()

        # Консоль логов
        log_frame = ttk.Frame(self)
        log_frame.grid(row=1, column=1, padx=16, pady=(0, 14), sticky="nsew")
        log_frame.columnconfigure(0, weight=1)

        self.log_text = tk.Text(
            log_frame,
            height=9,
            bg="#09090b",
            fg="#a7f3d0",
            insertbackground="#ffffff",
            font=("Consolas" if IS_WINDOWS else "Monospace", 9),
            relief="flat",
            padx=10,
            pady=8,
        )
        self.log_text.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=sb.set)

    def build_tab_connect(self):
        # USB блок
        c1 = ttk.Frame(self.tab_conn, style="Card.TFrame")
        c1.pack(fill="x", padx=14, pady=(14, 8))
        ttk.Label(c1, text="Подключение по USB и терминал", style="Card.TLabel", font=("Segoe UI" if IS_WINDOWS else "Sans", 11, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        row1 = ttk.Frame(c1, style="Card.TFrame")
        row1.pack(fill="x", padx=14, pady=(0, 12))

        b_shell = ttk.Button(row1, text="💻 Открыть ADB Shell", style="Accent.TButton", command=self.open_adb_shell)
        b_shell.pack(side="left", padx=(0, 8))
        ToolTip(b_shell, "Открыть интерактивную командную строку внутри выбранного Android-устройства")

        b_tcpip = ttk.Button(row1, text="📡 Включить Wi-Fi режим (tcpip 5555)", style="Dark.TButton", command=self.enable_tcpip)
        b_tcpip.pack(side="left")
        ToolTip(b_tcpip, "Перевести подключенный по USB смартфон в режим беспроводной отладки на порту 5555")

        # Wi-Fi Connect блок
        c2 = ttk.Frame(self.tab_conn, style="Card.TFrame")
        c2.pack(fill="x", padx=14, pady=8)
        ttk.Label(c2, text="Подключение по сети (ADB over Wi-Fi)", style="Card.TLabel", font=("Segoe UI" if IS_WINDOWS else "Sans", 11, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        row2 = ttk.Frame(c2, style="Card.TFrame")
        row2.pack(fill="x", padx=14, pady=(0, 12))

        self.wifi_ip_entry = ttk.Entry(row2, width=34)
        self.wifi_ip_entry.insert(0, "192.168.1.50:5555")
        self.wifi_ip_entry.pack(side="left", padx=(0, 8))

        b_wifi = ttk.Button(row2, text="🔗 Подключиться по Wi-Fi", style="Success.TButton", command=self.connect_wifi)
        b_wifi.pack(side="left")
        ToolTip(b_wifi, "Подключиться к устройству по IP:Порт с автоматическим сбросом зависших сессий")

        # Android 11+ Pair блок
        c3 = ttk.Frame(self.tab_conn, style="Card.TFrame")
        c3.pack(fill="x", padx=14, pady=8)
        ttk.Label(c3, text="Беспроводное сопряжение Android 11+ (adb pair)", style="Card.TLabel", font=("Segoe UI" if IS_WINDOWS else "Sans", 11, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        row3 = ttk.Frame(c3, style="Card.TFrame")
        row3.pack(fill="x", padx=14, pady=(0, 12))

        ttk.Label(row3, text="IP:Порт сопряжения:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.pair_ip_entry = ttk.Entry(row3, width=22)
        self.pair_ip_entry.pack(side="left", padx=(0, 10))

        ttk.Label(row3, text="Код (6 цифр):", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.pair_code_entry = ttk.Entry(row3, width=10)
        self.pair_code_entry.pack(side="left", padx=(0, 10))

        b_pair = ttk.Button(row3, text="🔐 Выполнить сопряжение", style="Accent.TButton", command=self.pair_wifi)
        b_pair.pack(side="left")
        ToolTip(b_pair, "Привязать устройство по коду из меню 'Отладка по Wi-Fi' на Android 11 и новее")

    def build_tab_apps(self):
        # Бэкап
        c1 = ttk.Frame(self.tab_apps, style="Card.TFrame")
        c1.pack(fill="x", padx=14, pady=(14, 8))
        ttk.Label(c1, text="Резервное копирование приложений на ПК", style="Card.TLabel", font=("Segoe UI" if IS_WINDOWS else "Sans", 11, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        r1 = ttk.Frame(c1, style="Card.TFrame")
        r1.pack(fill="x", padx=14, pady=(0, 12))

        b_b3 = ttk.Button(r1, text="💾 Бэкап сторонних APK", style="Accent.TButton", command=lambda: self.start_backup(False))
        b_b3.pack(side="left", padx=(0, 8))
        ToolTip(b_b3, "Сохранить все установленные пользователем APK-файлы в папку бэкапа на ПК")

        b_ball = ttk.Button(r1, text="📦 Бэкап ВСЕХ APK (включая системные)", style="Dark.TButton", command=lambda: self.start_backup(True))
        b_ball.pack(side="left", padx=(0, 8))
        ToolTip(b_ball, "Выгрузить все системные и пользовательские APK-пакеты с устройства")

        b_full_adb = ttk.Button(r1, text="🛡 Полный бэкап устройства (adb backup)", style="Warn.TButton", command=self.run_full_adb_backup)
        b_full_adb.pack(side="left")
        ToolTip(b_full_adb, "Создать единый архив backup.ab (требуется подтвердить на экране смартфона)")

        # Установка
        c2 = ttk.Frame(self.tab_apps, style="Card.TFrame")
        c2.pack(fill="x", padx=14, pady=8)
        ttk.Label(c2, text="Пакетная установка APK и работа со списками (.bat / .txt)", style="Card.TLabel", font=("Segoe UI" if IS_WINDOWS else "Sans", 11, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        r2 = ttk.Frame(c2, style="Card.TFrame")
        r2.pack(fill="x", padx=14, pady=(0, 8))

        b_inst_dir = ttk.Button(r2, text="📲 Установить всё из папки бэкапа", style="Success.TButton", command=self.restore_from_backup_dir)
        b_inst_dir.pack(side="left", padx=(0, 8))
        ToolTip(b_inst_dir, "Установить все APK и Split-пакеты из папки бэкапа на устройство")

        b_inst_files = ttk.Button(r2, text="➕ Выбрать APK файлы", style="Accent.TButton", command=self.pick_and_install_apks)
        b_inst_files.pack(side="left", padx=(0, 8))
        ToolTip(b_inst_files, "Выбрать один или несколько APK файлов для установки")

        b_inst_list = ttk.Button(r2, text="📄 Загрузить список (.bat / .txt)", style="Dark.TButton", command=self.pick_install_list)
        b_inst_list.pack(side="left", padx=(0, 8))
        ToolTip(b_inst_list, "Запустить установку по текстовому или bat-списку путей с сохранением отчёта")

        b_gen_bat = ttk.Button(r2, text="📝 Создать .bat список из APK", style="Dark.TButton", command=self.generate_install_bat)
        b_gen_bat.pack(side="left")
        ToolTip(b_gen_bat, "Выбрать APK файлы и сгенерировать готовый скрипт установки .bat")

        drop_lbl = tk.Label(
            c2,
            text="⬇ Перетащите сюда .apk файлы или списки .bat / .txt для мгновенной установки",
            bg="#18181b",
            fg="#38bdf8",
            font=("Segoe UI" if IS_WINDOWS else "Sans", 10, "bold"),
            pady=14,
            relief="groove",
            bd=1,
        )
        drop_lbl.pack(fill="x", padx=14, pady=(4, 14))

    def build_tab_clean(self):
        top = ttk.Frame(self.tab_clean, style="Card.TFrame")
        top.pack(fill="x", padx=14, pady=(14, 8))

        r1 = ttk.Frame(top, style="Card.TFrame")
        r1.pack(fill="x", padx=14, pady=10)

        self.clean_search_var = tk.StringVar()
        ent = ttk.Entry(r1, textvariable=self.clean_search_var, width=36)
        ent.pack(side="left", padx=(0, 8))
        ent.bind("<Return>", lambda e: self.search_packages_to_remove())

        b_find = ttk.Button(r1, text="🔍 Найти пакеты", style="Accent.TButton", command=self.search_packages_to_remove)
        b_find.pack(side="left", padx=(0, 8))
        ToolTip(b_find, "Найти установленные пакеты по части имени (например: xiaomi, yandex, facebook)")

        b_del_list = ttk.Button(r1, text="🗑 Удалить по списку (.bat / .txt)", style="Danger.TButton", command=self.pick_uninstall_list)
        b_del_list.pack(side="left")
        ToolTip(b_del_list, "Загрузить список пакетов для массового удаления и сохранить отчёт в ту же папку")

        list_frame = ttk.Frame(self.tab_clean)
        list_frame.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.clean_listbox = tk.Listbox(
            list_frame,
            bg="#222226",
            fg="#f4f4f5",
            selectbackground="#dc2626",
            font=("Consolas" if IS_WINDOWS else "Monospace", 10),
            relief="flat",
        )
        self.clean_listbox.grid(row=0, column=0, sticky="nsew")

        b_del_sel = ttk.Button(self.tab_clean, text="❌ Удалить выбранный пакет (--user 0)", style="Danger.TButton", command=self.uninstall_selected_from_list)
        b_del_sel.pack(padx=14, pady=(0, 12), anchor="e")
        ToolTip(b_del_sel, "Безопасно удалить выбранное приложение для текущего пользователя (без root)")

    def build_tab_launch(self):
        top = ttk.Frame(self.tab_launch, style="Card.TFrame")
        top.pack(fill="x", padx=14, pady=(14, 8))

        r1 = ttk.Frame(top, style="Card.TFrame")
        r1.pack(fill="x", padx=14, pady=10)

        self.launch_filter_var = tk.StringVar()
        self.launch_filter_var.trace_add("write", lambda *a: self.filter_launch_list())
        ent = ttk.Entry(r1, textvariable=self.launch_filter_var, width=36)
        ent.pack(side="left", padx=(0, 8))

        b_load = ttk.Button(r1, text="🔄 Загрузить список приложений", style="Accent.TButton", command=self.load_launch_packages)
        b_load.pack(side="left")
        ToolTip(b_load, "Получить список всех приложений с устройства для быстрого запуска")

        list_frame = ttk.Frame(self.tab_launch)
        list_frame.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)

        self.launch_listbox = tk.Listbox(
            list_frame,
            bg="#222226",
            fg="#f4f4f5",
            selectbackground="#0284c7",
            font=("Consolas" if IS_WINDOWS else "Monospace", 10),
            relief="flat",
        )
        self.launch_listbox.grid(row=0, column=0, sticky="nsew")
        self.launch_listbox.bind("<Double-Button-1>", lambda e: self.launch_selected_app())

        b_run = ttk.Button(self.tab_launch, text="▶ Запустить на экране устройства", style="Success.TButton", command=self.launch_selected_app)
        b_run.pack(padx=14, pady=(0, 12), anchor="e")
        ToolTip(b_run, "Запустить выбранное приложение на экране смартфона (через monkey launcher)")

    def setup_drag_and_drop(self):
        try:
            import windnd
            if IS_WINDOWS:
                windnd.hook_dropfiles(self, func=self.on_files_dropped_win)
        except Exception:
            pass

    def on_files_dropped_win(self, files):
        paths = []
        for f in files:
            if isinstance(f, bytes):
                for enc in ("utf-8", "cp1251", "cp866"):
                    try:
                        paths.append(f.decode(enc))
                        break
                    except Exception:
                        pass
            else:
                paths.append(str(f))
        self.handle_dropped_paths(paths)

    def handle_dropped_paths(self, paths):
        if not paths:
            return
        active_tab = self.notebook.index(self.notebook.select())
        apk_files = [p for p in paths if p.lower().endswith(".apk")]
        list_files = [p for p in paths if p.lower().endswith((".bat", ".cmd", ".txt"))]

        if active_tab == 2 and list_files:
            for lf in list_files:
                self.process_uninstall_list_file(lf)
            return

        if apk_files:
            self.notebook.select(1)
            self.install_apk_list(apk_files)
        elif list_files:
            self.notebook.select(1)
            for lf in list_files:
                self.process_install_list_file(lf)

    def log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert("end", f"[{ts}] {msg}\n")
        self.log_text.see("end")

    def refresh_connections(self):
        adb = self.get_adb_bin()
        if not adb:
            self.adb_status_lbl.configure(text="● ADB: НЕ НАЙДЕН", foreground="#ef4444")
            self.log("ADB не найден. Нажмите 'Скачать чистые утилиты ADB'.")
            return

        self.adb_status_lbl.configure(text="● ADB: Готов", foreground="#22c55e")
        code, out, err = self.run_adb(["devices", "-l"])
        if code != 0:
            self.log(f"Ошибка опроса устройств: {err}")
            return

        lines = [l.strip() for l in out.splitlines()[1:] if l.strip()]
        if any("offline" in l for l in lines):
            self.log("[!] Обнаружена зависшая сессия (offline). Автосброс...")
            self.fix_offline_sessions(silent=True)
            _, out, _ = self.run_adb(["devices", "-l"])
            lines = [l.strip() for l in out.splitlines()[1:] if l.strip()]

        self.device_map.clear()
        labels = []
        for line in lines:
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            conn_type = "Wi-Fi" if ":" in serial else "USB"
            model_match = re.search(r"model:(\S+)", line)
            model = model_match.group(1) if model_match else "Android"
            if state == "device":
                lbl = f"[{conn_type}] {model} ({serial})"
                self.device_map[lbl] = serial
                labels.append(lbl)
            elif state == "unauthorized":
                self.log(f"[ВНИМАНИЕ] {serial} не авторизован — подтвердите отладку на экране телефона!")

        if labels:
            self.device_combo["values"] = labels
            if self.device_var.get() not in labels:
                self.device_var.set(labels[0])
            self.log(f"Найдено активных устройств: {len(labels)}")
        else:
            self.device_combo["values"] = ["Нет подключенных устройств"]
            self.device_var.set("Нет подключенных устройств")
            self.log("Активные устройства не обнаружены.")

    def fix_offline_sessions(self, silent=False):
        if not silent:
            self.log("Выполняется принудительный сброс сессий ADB...")
        self.run_adb(["disconnect"], timeout=10)
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/F", "/IM", "adb.exe"], capture_output=True)
        else:
            subprocess.run(["pkill", "-9", "adb"], capture_output=True)
        self.run_adb(["start-server"], timeout=15)
        if not silent:
            self.log("Сервер ADB перезапущен.")
            self.refresh_connections()

    def open_adb_shell(self):
        serial = self.get_selected_serial()
        adb = self.get_adb_bin()
        if not serial or not adb:
            self.log("Выберите подключенное устройство для запуска оболочки.")
            return
        try:
            open_terminal_with_command([adb, "-s", serial, "shell"])
            self.log(f"Открыт терминал ADB Shell для {serial}")
        except Exception as e:
            self.log(f"Ошибка запуска терминала: {e}")

    def enable_tcpip(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Сначала подключите устройство по USB.")
            return
        code, out, err = self.run_adb(["-s", serial, "tcpip", "5555"])
        self.log(out or err or "Порт 5555 активирован. Теперь можно отключить кабель и подключиться по IP.")

    def connect_wifi(self):
        ip = self.wifi_ip_entry.get().strip()
        if not ip:
            return
        if ":" not in ip:
            ip += ":5555"
        self.run_adb(["disconnect", ip], timeout=5)
        self.log(f"Подключение по Wi-Fi к {ip}...")
        code, out, err = self.run_adb(["connect", ip], timeout=15)
        self.log(out or err)
        self.refresh_connections()

    def pair_wifi(self):
        ip_port = self.pair_ip_entry.get().strip()
        code_str = self.pair_code_entry.get().strip()
        if not ip_port or not code_str:
            self.log("Укажите IP:Порт сопряжения и 6-значный код.")
            return
        self.log(f"Сопряжение с {ip_port}...")
        code, out, err = self.run_adb(["pair", ip_port, code_str], timeout=15)
        self.log(out or err)
        if "Successfully paired" in out:
            host = ip_port.split(":")[0]
            self.wifi_ip_entry.delete(0, "end")
            self.wifi_ip_entry.insert(0, f"{host}:5555")

    def reboot_device(self, mode):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return
        args = ["-s", serial, "reboot"] if mode == "system" else ["-s", serial, "reboot", mode]
        self.run_adb(args)
        self.log(f"Отправлена команда перезагрузки ({mode}) для {serial}")

    def download_platform_tools(self):
        def worker():
            url = (
                "https://dl.google.com/android/repository/platform-tools-latest-windows.zip"
                if IS_WINDOWS
                else "https://dl.google.com/android/repository/platform-tools-latest-linux.zip"
            )
            zip_path = os.path.join(self.adb_base_dir, "pt.zip")
            self.after(0, lambda: self.log(f"Скачивание Platform-Tools с {url}..."))
            try:
                urllib.request.urlretrieve(url, zip_path)
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(self.adb_base_dir)
                extracted = os.path.join(self.adb_base_dir, "platform-tools")
                for item in os.listdir(extracted):
                    src = os.path.join(extracted, item)
                    dst = os.path.join(self.adb_base_dir, item)
                    if os.path.isfile(src):
                        shutil.copy2(src, dst)
                        if not IS_WINDOWS:
                            os.chmod(dst, 0o755)
                shutil.rmtree(extracted, ignore_errors=True)
                os.remove(zip_path)
                self.after(0, lambda: self.log(f"Утилиты ADB успешно установлены в {self.adb_base_dir}"))
                self.after(0, self.refresh_connections)
            except Exception as e:
                self.after(0, lambda: self.log(f"Ошибка загрузки ADB: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    def start_backup(self, include_system):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return

        def worker():
            flag = [] if include_system else ["-3"]
            code, out, err = self.run_adb(["-s", serial, "shell", "pm", "list", "packages"] + flag)
            if code != 0:
                self.after(0, lambda: self.log(f"Ошибка получения пакетов: {err}"))
                return
            pkgs = [l.replace("package:", "").strip() for l in out.splitlines() if l.strip()]
            self.after(0, lambda: self.log(f"Начинаем бэкап {len(pkgs)} пакетов в {self.backup_dir}..."))
            for pkg in pkgs:
                _, p_out, _ = self.run_adb(["-s", serial, "shell", "pm", "path", pkg])
                apk_paths = [l.replace("package:", "").strip() for l in p_out.splitlines() if l.strip()]
                if not apk_paths:
                    continue
                pkg_dir = os.path.join(self.backup_dir, pkg)
                os.makedirs(pkg_dir, exist_ok=True)
                for ap in apk_paths:
                    self.run_adb(["-s", serial, "pull", ap, pkg_dir], timeout=120)
            self.after(0, lambda: self.log("Резервное копирование завершено!"))

        threading.Thread(target=worker, daemon=True).start()

    def run_full_adb_backup(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return
        out_file = os.path.join(self.backup_dir, f"full_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.ab")
        self.log("Запуск полного бэкапа. Подтвердите операцию на экране смартфона!")
        threading.Thread(
            target=lambda: (
                self.run_adb(["-s", serial, "backup", "-apk", "-shared", "-all", "-f", out_file], timeout=600),
                self.after(0, lambda: self.log(f"Полный бэкап завершён: {out_file}")),
            ),
            daemon=True,
        ).start()

    def restore_from_backup_dir(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return

        def worker():
            loose = glob.glob(os.path.join(self.backup_dir, "*.apk"))
            dirs = [d for d in os.listdir(self.backup_dir) if os.path.isdir(os.path.join(self.backup_dir, d))]
            self.after(0, lambda: self.log("Запуск пакетного восстановления из папки бэкапа..."))
            for apk in loose:
                _, out, err = self.run_adb(["-s", serial, "install", "-r", apk], timeout=180)
                self.after(0, lambda a=os.path.basename(apk), r=(out or err): self.log(f"{a}: {r}"))
            for d in dirs:
                apks = glob.glob(os.path.join(self.backup_dir, d, "*.apk"))
                if len(apks) == 1:
                    _, out, err = self.run_adb(["-s", serial, "install", "-r", apks[0]], timeout=180)
                    self.after(0, lambda n=d, r=(out or err): self.log(f"{n}: {r}"))
                elif len(apks) > 1:
                    _, out, err = self.run_adb(["-s", serial, "install-multiple", "-r"] + apks, timeout=240)
                    self.after(0, lambda n=d, r=(out or err): self.log(f"{n} (Split): {r}"))
            self.after(0, lambda: self.log("Восстановление завершено."))

        threading.Thread(target=worker, daemon=True).start()

    def pick_and_install_apks(self):
        files = filedialog.askopenfilenames(title="Выберите APK файлы", filetypes=[("Android APK", "*.apk")])
        if files:
            self.install_apk_list(list(files))

    def install_apk_list(self, apk_paths):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return

        def worker():
            for path in apk_paths:
                name = os.path.basename(path)
                self.after(0, lambda n=name: self.log(f"Установка {n}..."))
                _, out, err = self.run_adb(["-s", serial, "install", "-r", path], timeout=180)
                self.after(0, lambda n=name, r=(out or err): self.log(f"  -> {n}: {r}"))

        threading.Thread(target=worker, daemon=True).start()

    def read_text_auto_encoding(self, filepath):
        for enc in ("utf-8-sig", "utf-8", "cp1251", "cp866"):
            try:
                with open(filepath, "r", encoding=enc) as f:
                    return f.read()
            except Exception:
                continue
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    def pick_install_list(self):
        fp = filedialog.askopenfilename(title="Выберите список установки", filetypes=[("Списки", "*.bat *.cmd *.txt")])
        if fp:
            self.process_install_list_file(fp)

    def process_install_list_file(self, list_path):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return

        content = self.read_text_auto_encoding(list_path)
        apk_paths = []
        for line in content.splitlines():
            m = re.search(r'"([^"]+\.apk)"', line, re.IGNORECASE)
            if m:
                apk_paths.append(m.group(1))
            else:
                m2 = re.search(r'(\S+\.apk)', line, re.IGNORECASE)
                if m2:
                    apk_paths.append(m2.group(1))

        if not apk_paths:
            self.log("В выбранном файле не найдено путей к .apk")
            return

        def worker():
            report_lines = [f"Отчёт установки по списку: {os.path.basename(list_path)}", f"Устройство: {serial}", "=" * 50]
            ok_cnt, err_cnt = 0, 0
            for ap in apk_paths:
                if not os.path.exists(ap):
                    msg = f"[НЕ НАЙДЕН] {ap}"
                    report_lines.append(msg)
                    err_cnt += 1
                    self.after(0, lambda m=msg: self.log(m))
                    continue
                code, out, err = self.run_adb(["-s", serial, "install", "-r", ap], timeout=180)
                res = out or err
                if code == 0 and "Success" in res:
                    msg = f"[OK] {os.path.basename(ap)}"
                    ok_cnt += 1
                else:
                    msg = f"[ОШИБКА] {os.path.basename(ap)} -> {res}"
                    err_cnt += 1
                report_lines.append(msg)
                self.after(0, lambda m=msg: self.log(m))

            report_lines.append("=" * 50)
            report_lines.append(f"Итого: успешно {ok_cnt}, ошибок {err_cnt}")
            base_dir = os.path.dirname(list_path)
            base_name = os.path.splitext(os.path.basename(list_path))[0]
            rep_path = os.path.join(base_dir, f"{base_name}_отчет_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.txt")
            with open(rep_path, "w", encoding="utf-8") as rf:
                rf.write("\n".join(report_lines))
            self.after(0, lambda p=rep_path: self.log(f"Отчёт сохранён: {p}"))

        threading.Thread(target=worker, daemon=True).start()

    def generate_install_bat(self):
        files = filedialog.askopenfilenames(title="Выберите APK для генерации списка", filetypes=[("Android APK", "*.apk")])
        if not files:
            return
        save_path = filedialog.asksaveasfilename(title="Сохранить список .bat", defaultextension=".bat", filetypes=[("Batch Script", "*.bat")])
        if not save_path:
            return
        lines = ["@echo off", "chcp 65001 >nul"]
        for f in files:
            norm = os.path.normpath(f)
            lines.append(f'adb install -r "{norm}"')
        lines.append("pause")
        with open(save_path, "w", encoding="utf-8") as sf:
            sf.write("\n".join(lines))
        self.log(f"Список установки сохранён: {save_path}")

    def search_packages_to_remove(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return
        q = self.clean_search_var.get().strip().lower()
        code, out, err = self.run_adb(["-s", serial, "shell", "pm", "list", "packages"])
        if code != 0:
            self.log(f"Ошибка: {err}")
            return
        self.clean_listbox.delete(0, "end")
        for line in out.splitlines():
            pkg = line.replace("package:", "").strip()
            if pkg and (not q or q in pkg.lower()):
                self.clean_listbox.insert("end", pkg)

    def uninstall_selected_from_list(self):
        serial = self.get_selected_serial()
        sel = self.clean_listbox.curselection()
        if not serial or not sel:
            return
        pkg = self.clean_listbox.get(sel[0])
        code, out, err = self.run_adb(["-s", serial, "shell", "pm", "uninstall", "--user", "0", pkg])
        self.log(f"Удаление {pkg}: {out or err}")
        if code == 0 and "Success" in out:
            self.clean_listbox.delete(sel[0])

    def pick_uninstall_list(self):
        fp = filedialog.askopenfilename(title="Выберите список для удаления", filetypes=[("Списки", "*.bat *.cmd *.txt")])
        if fp:
            self.process_uninstall_list_file(fp)

    def process_uninstall_list_file(self, list_path):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return
        content = self.read_text_auto_encoding(list_path)
        pkgs = []
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "::", "@", "rem ", "REM ", "echo", "chcp", "pause")):
                continue
            m = re.search(r"uninstall\s+(?:--user\s+\d+\s+)?([a-zA-Z0-9_\.]+)", line)
            if m:
                pkgs.append(m.group(1))
            elif line.startswith("package:"):
                pkgs.append(line.replace("package:", "").strip())
            elif re.match(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$", line):
                pkgs.append(line)

        if not pkgs:
            self.log("В файле не найдено имён пакетов для удаления.")
            return

        def worker():
            report_lines = [f"Отчёт удаления по списку: {os.path.basename(list_path)}", f"Устройство: {serial}", "=" * 50]
            ok_cnt, err_cnt = 0, 0
            for pkg in pkgs:
                code, out, err = self.run_adb(["-s", serial, "shell", "pm", "uninstall", "--user", "0", pkg])
                res = out or err
                if code == 0 and "Success" in res:
                    msg = f"[УДАЛЁН] {pkg}"
                    ok_cnt += 1
                else:
                    msg = f"[ОШИБКА] {pkg} -> {res}"
                    err_cnt += 1
                report_lines.append(msg)
                self.after(0, lambda m=msg: self.log(m))

            report_lines.append("=" * 50)
            report_lines.append(f"Итого: удалено {ok_cnt}, ошибок {err_cnt}")
            base_dir = os.path.dirname(list_path)
            base_name = os.path.splitext(os.path.basename(list_path))[0]
            rep_path = os.path.join(base_dir, f"{base_name}_отчет_удаления_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.txt")
            with open(rep_path, "w", encoding="utf-8") as rf:
                rf.write("\n".join(report_lines))
            self.after(0, lambda p=rep_path: self.log(f"Отчёт удаления сохранён: {p}"))

        threading.Thread(target=worker, daemon=True).start()

    def load_launch_packages(self):
        serial = self.get_selected_serial()
        if not serial:
            self.log("Устройство не выбрано.")
            return
        code, out, err = self.run_adb(["-s", serial, "shell", "pm", "list", "packages"])
        if code != 0:
            self.log(f"Ошибка: {err}")
            return
        self.all_launch_packages = sorted([l.replace("package:", "").strip() for l in out.splitlines() if l.strip()])
        self.filter_launch_list()
        self.log(f"Загружено приложений: {len(self.all_launch_packages)}")

    def filter_launch_list(self):
        q = self.launch_filter_var.get().strip().lower()
        self.launch_listbox.delete(0, "end")
        for pkg in self.all_launch_packages:
            if not q or q in pkg.lower():
                self.launch_listbox.insert("end", pkg)

    def launch_selected_app(self):
        serial = self.get_selected_serial()
        sel = self.launch_listbox.curselection()
        if not serial or not sel:
            return
        pkg = self.launch_listbox.get(sel[0])
        code, out, err = self.run_adb(["-s", serial, "shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"])
        self.log(f"Запуск {pkg}: {out or err}")


if __name__ == "__main__":
    app = SADBFullApp()
    app.mainloop()
