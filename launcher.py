"""One-window controller for the local server and its private tunnel."""
from http.client import HTTPConnection, HTTPException
import os
from pathlib import Path
import re
import socket
import subprocess
import time
import tkinter as tk
from tkinter import messagebox
import uuid

import pywintypes
import win32con
import win32event
import win32job
import win32process

import manage as m
import tunnel

BG, PANEL, LINE = "#10161f", "#192330", "#334155"
TEXT, DIM, GOLD, OK, RED = "#f2f4f7", "#aebdce", "#efc788", "#70dcb7", "#ff9f96"
NAME = "PoE-2-MCP"
ICON = m.ROOT / "assets" / "PoE-2-MCP.ico"


def shortcut():
    from win32com.client import Dispatch
    shell = Dispatch("WScript.Shell")
    path = Path(shell.SpecialFolders("Desktop")) / (NAME + ".lnk")
    link = shell.CreateShortcut(str(path))
    exe = m.PY.with_name("pythonw.exe")
    if path.exists() and Path(link.TargetPath) != exe:
        raise FileExistsError(path)
    link.TargetPath = str(exe)
    link.Arguments = f'"{m.ROOT / "launcher.py"}"'
    link.WorkingDirectory = str(m.ROOT)
    link.IconLocation = f"{ICON},0"
    link.Description = "Path of Building для PoE2 и частный туннель ChatGPT"
    link.Save()
    print(path)


class Child:
    """Keep the venv redirector, its Python process and PoB workers together."""
    def __init__(self, program, args, env):
        self.job = win32job.CreateJobObject(None, "PoE2-" + uuid.uuid4().hex)
        kind = win32job.JobObjectExtendedLimitInformation
        limits = win32job.QueryInformationJobObject(self.job, kind)
        limits["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(self.job, kind, limits)
        flags = win32con.CREATE_NO_WINDOW | win32con.CREATE_SUSPENDED | win32con.CREATE_UNICODE_ENVIRONMENT
        self.process, thread, _, _ = win32process.CreateProcess(
            str(program), subprocess.list2cmdline([str(program), *args]), None, None, False,
            flags, env, str(m.ROOT), win32process.STARTUPINFO())
        try:
            win32job.AssignProcessToJobObject(self.job, self.process)
            win32process.ResumeThread(thread)
        except Exception:
            win32process.TerminateProcess(self.process, 1)
            raise
        finally:
            thread.Close()

    def exited(self):
        return win32event.WaitForSingleObject(self.process, 0) == win32con.WAIT_OBJECT_0

    def stop(self):
        self.job.Close()
        win32event.WaitForSingleObject(self.process, 1500)
        self.process.Close()


def ready(port, path, token=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=0.25)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return response.status == 200 and (token is None or response.read(128) == token.encode())
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


class Launcher:
    def __init__(self, root):
        self.root = root
        root.title(NAME)
        root.iconbitmap(str(ICON))
        root.configure(bg=BG)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.server = self.client = None
        self.health = None
        self.online = False
        self.use_tunnel = tk.BooleanVar(value=True)
        self.ident = tk.StringVar(value=m.version(m.TUNNEL_ID) or "")
        self.key = tk.StringVar()
        self.note = tk.StringVar()
        self.layout()
        self.saved_status()
        root.after(400, self.poll)

    def layout(self):
        def label(parent, text, color=TEXT, size=10, weight="normal", **kw):
            return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                            font=("Segoe UI", size, weight), **kw)

        def button(parent, text, command, bg=LINE, fg=TEXT):
            return tk.Button(parent, text=text, command=command, bg=bg, fg=fg,
                             activebackground=TEXT, activeforeground=BG, relief="flat",
                             disabledforeground="#758397", bd=0, padx=14, pady=8,
                             font=("Segoe UI", 10, "bold"), cursor="hand2")

        main = tk.Frame(self.root, bg=BG, padx=26, pady=22)
        main.pack()
        head = tk.Frame(main, bg=BG)
        head.pack(fill="x", pady=(0, 17))
        label(head, NAME, TEXT, 18, "bold").pack(side="left")
        label(head, "PoB  " + (m.version(m.CURRENT) or "—"), GOLD, 11, "bold").pack(side="right")
        panel = tk.Frame(main, bg=PANEL, padx=16, pady=12)
        panel.pack(fill="x")
        self.status = []
        for name in ("Локальный сервер", "Туннель ChatGPT"):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", pady=3)
            label(row, name, size=11).pack(side="left")
            state = label(row, "", DIM, 10, "bold")
            state.pack(side="right")
            self.status.append(state)
        self.reset_status()
        self.check = tk.Checkbutton(main, text="Подключать ChatGPT при запуске", variable=self.use_tunnel,
                                    bg=BG, fg=TEXT, selectcolor=PANEL, activebackground=BG,
                                    activeforeground=GOLD, font=("Segoe UI", 11), bd=0)
        self.check.pack(anchor="w", pady=(18, 8))
        self.fields = []
        for title, var in (("ID туннеля", self.ident), ("API-ключ туннеля", self.key)):
            label(main, title, DIM).pack(fill="x", pady=(6, 4))
            entry = tk.Entry(main, textvariable=var, show="●" if var is self.key else "",
                             bg=PANEL, fg=TEXT, insertbackground=TEXT, relief="flat",
                             highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD,
                             disabledbackground=PANEL, disabledforeground=DIM,
                             font=("Consolas", 11), width=52)
            entry.pack(fill="x", ipady=7)
            self.fields.append(entry)
        actions = tk.Frame(main, bg=BG)
        actions.pack(fill="x", pady=(12, 0))
        self.save_button = button(actions, "Сохранить", self.save)
        self.save_button.pack(side="left")
        self.forget_button = button(actions, "Удалить ключ", self.forget, BG, DIM)
        self.forget_button.pack(side="left", padx=6)
        label(main, "", DIM, textvariable=self.note, width=55, height=3,
              justify="left", wraplength=430).pack(fill="x", pady=7)
        self.start_button = button(main, "Запустить", self.toggle, GOLD, BG)
        self.start_button.pack(fill="x", ipady=4)
        label(main, "Закрытие окна остановит запущенные процессы.", DIM, 9).pack(pady=(12, 0))

    def reset_status(self):
        for row in self.status:
            row.configure(text="●  Остановлен", fg=DIM)

    def saved_status(self):
        try:
            saved = self.ident.get() and tunnel.read_key(self.ident.get())
        except (ValueError, pywintypes.error):
            self.note.set("Проверьте ID и доступ к Диспетчеру учётных данных Windows.")
            return
        self.note.set("Ключ сохранён в Windows. Для замены введите новый." if saved else
                      "Введите ID и ключ один раз. Ключ сохранится в Windows при запуске или по кнопке «Сохранить».")

    def save(self):
        try:
            ident = tunnel.validate_id(self.ident.get().strip())
            key = self.key.get().strip()
            if key:
                tunnel.save_key(ident, key)
                self.key.set("")
            elif not tunnel.read_key(ident):
                raise ValueError("Введите API-ключ для этого туннеля.")
            m.remember(m.TUNNEL_ID, ident)
            self.ident.set(ident)
            self.saved_status()
            return True
        except ValueError as exc:
            self.note.set(str(exc))
        except (OSError, pywintypes.error):
            self.note.set("Не удалось сохранить настройки. Проверьте доступ к Windows и папке .local.")
        return False

    def forget(self):
        try:
            ident = tunnel.validate_id(self.ident.get().strip())
            if not tunnel.read_key(ident):
                self.note.set("Для этого ID нет сохранённого ключа.")
            elif messagebox.askyesno(NAME, "Удалить сохранённый ключ этого туннеля из Windows?"):
                tunnel.delete_key(ident)
                self.key.set("")
                self.note.set("Ключ удалён из Windows. Сам ключ OpenAI остаётся действующим.")
        except ValueError as exc:
            self.note.set(str(exc))
        except pywintypes.error:
            self.note.set("Не удалось удалить ключ из Windows.")

    def toggle(self):
        if self.server:
            self.stop()
            return
        if self.use_tunnel.get() and not self.save():
            return
        try:
            with socket.socket() as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                probe.bind(("127.0.0.1", m.PORT))
        except OSError:
            self.note.set(f"Порт {m.PORT} занят. Закройте другой экземпляр сервера.")
            return
        self.token = uuid.uuid4().hex
        self.started = time.monotonic()
        env = {**os.environ, "POE2_LAUNCH_ID": self.token}
        env.pop("CONTROL_PLANE_API_KEY", None)
        try:
            self.server = Child(m.PY, ["server.py"], env)
        except (OSError, pywintypes.error):
            self.note.set("Запуск не удался. Проверьте установку командой python manage.py install.")
            return
        self.lock(True)
        self.status[0].configure(text="●  Запуск…", fg=GOLD)
        self.status[1].configure(text="Ожидание" if self.use_tunnel.get() else "Отключён")
        self.note.set("Проверяю запуск сервера…")

    def lock(self, running):
        self.start_button.configure(text="Остановить" if running else "Запустить")
        for widget in [*self.fields, self.check, self.save_button, self.forget_button]:
            widget.configure(state="disabled" if running else "normal")

    def connect(self):
        ident = self.ident.get()
        key = tunnel.read_key(ident)
        if not key:
            raise ValueError("Ключ не найден. Сохраните его заново.")
        args, env = tunnel.client_args(ident, key)
        self.health = m.LOCAL / f"health-{self.token}.txt"
        self.client = Child(m.TUNNEL, ["run", *args, "--health.url-file", str(self.health)], env)
        self.status[1].configure(text="●  Подключение…", fg=GOLD)
        self.note.set("Ожидаю готовности tunnel-client…")

    def poll(self):
        try:
            self.tick()
        except (OSError, pywintypes.error, ValueError):
            self.stop("Ошибка запуска. Проверьте ID, сохранённый ключ и установку tunnel-client.")
        finally:
            self.root.after(750, self.poll)

    def tick(self):
        if not self.server:
            return
        if self.server.exited():
            self.stop("Сервер завершился. Проверьте установку командой python manage.py check.")
            return
        if not self.online:
            if not ready(m.PORT, "/launcher-ready", self.token):
                if time.monotonic() - self.started > 20:
                    self.stop("Сервер не ответил за 20 секунд. Проверьте установку и порт.")
                return
            self.online = True
            self.status[0].configure(text="●  Работает", fg=OK)
            self.note.set(m.MCP_URL)
            if self.use_tunnel.get():
                self.connect()
        if self.client:
            if self.client.exited():
                self.stop("Туннель завершился. Проверьте ID, права ключа и сеть. Диагностика — python manage.py tunnel.")
                self.status[1].configure(text="●  Ошибка", fg=RED)
                return
            url = m.version(self.health) or ""
            match = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/?", url)
            if match and ready(int(match[1]), "/readyz"):
                self.status[1].configure(text="●  Готов", fg=OK)
                self.note.set("Клиент туннеля готов. Проверьте вызов list_builds в ChatGPT.")
            else:
                self.status[1].configure(text="●  Подключение…", fg=GOLD)
                self.note.set("Ожидаю готовности клиента. Если подключение затянулось, проверьте сеть, ID и права ключа.")

    def stop(self, note="Запущенные процессы остановлены."):
        for child in (self.client, self.server):
            if child:
                child.stop()
        self.client = self.server = None
        self.online = False
        if self.health:
            self.health.unlink(missing_ok=True)
            self.health = None
        self.reset_status()
        self.lock(False)
        self.note.set(note)

    def close(self):
        self.stop()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Launcher(root)
    root.mainloop()
