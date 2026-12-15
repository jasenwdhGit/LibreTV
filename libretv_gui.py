# -*- coding: utf-8 -*-
"""
LibreTV 服务控制器 (PyQt5)
功能：一键启动 / 关闭 LibreTV 服务，实时日志，状态检测，打开浏览器
用法：python libretv_gui.py
"""
import os
import sys
import json
import socket
import subprocess
import webbrowser
from pathlib import Path

from PyQt5.QtCore import QThread, pyqtSignal, Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QGroupBox, QMessageBox, QFileDialog
)
from PyQt5.QtGui import QFont, QTextCursor, QDesktopServices
from PyQt5.QtCore import QUrl

PORT = 8080
NODE_BIN = r"C:\Users\jasen\.workbuddy\binaries\node\versions\22.23.4-6"
NPM_CMD = os.path.join(NODE_BIN, "npm.cmd")
CONFIG_FILE = Path(__file__).with_name("libretv_gui_config.json")
DEFAULT_CONFIG = {
    "project_dir": r"C:\Users\jasen\Documents\LibreTV",
    "password": "",  # 首次运行请在界面中填写访问密码，保存到本地 libretv_gui_config.json（不入库）
}


# ---------- 配置读写 ----------
def load_config():
    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return {**DEFAULT_CONFIG, **data}
    except Exception:
        pass
    return dict(DEFAULT_CONFIG)


def save_config(cfg):
    try:
        CONFIG_FILE.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        print("save config failed:", e)


# ---------- 端口工具 ----------
def is_port_open(port=PORT, host="127.0.0.1", timeout=0.5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def find_pid_by_port(port=PORT):
    """返回监听指定端口的 PID 列表（Windows netstat）"""
    pids = set()
    try:
        out = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True, timeout=5,
            encoding="gbk", errors="replace"
        ).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[3] == "LISTENING":
                if parts[1].endswith(f":{port}"):
                    pids.add(parts[4])
    except Exception:
        pass
    return list(pids)


def kill_port_processes(port=PORT):
    killed = []
    for pid in find_pid_by_port(port):
        try:
            subprocess.run(
                ["taskkill", "/PID", pid, "/T", "/F"],
                capture_output=True, timeout=10
            )
            killed.append(pid)
        except Exception:
            pass
    return killed


# ---------- 服务进程线程 ----------
class ServerWorker(QThread):
    log_signal = pyqtSignal(str)
    started_signal = pyqtSignal()
    ready_signal = pyqtSignal()
    finished_signal = pyqtSignal()
    error_signal = pyqtSignal(str)

    def __init__(self, project_dir, password):
        super().__init__()
        self.project_dir = project_dir
        self.password = password
        self.proc = None

    def run(self):
        if not os.path.isdir(self.project_dir):
            self.error_signal.emit(f"项目目录不存在：{self.project_dir}")
            self.finished_signal.emit()
            return

        env = os.environ.copy()
        env["PASSWORD"] = self.password
        # npm 不在系统 PATH 中，把 Node 目录加到 PATH 前面
        env["PATH"] = NODE_BIN + os.pathsep + env.get("PATH", "")

        flags = subprocess.CREATE_NEW_PROCESS_GROUP
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            flags |= subprocess.CREATE_NO_WINDOW

        self.log_signal.emit("> 正在启动服务（npm start）…")
        try:
            self.proc = subprocess.Popen(
                ["cmd", "/c", NPM_CMD, "start"],
                cwd=self.project_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=flags,
            )
            self.started_signal.emit()
            self.log_signal.emit("> 进程已启动，等待就绪…")
            for line in iter(self.proc.stdout.readline, ""):
                if not line:
                    break
                self.log_signal.emit(line.rstrip())
                if "Ready in" in line or "✓ Ready" in line:
                    self.ready_signal.emit()
                if self.isInterruptionRequested():
                    break
            if self.proc.stdout:
                self.proc.stdout.close()
            self.proc.wait()
        except Exception as e:
            self.error_signal.emit(f"启动失败：{e}")
        finally:
            self.finished_signal.emit()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(self.proc.pid), "/T", "/F"],
                    capture_output=True, timeout=10
                )
            except Exception:
                pass
        self.requestInterruption()


# ---------- 主窗口 ----------
class Controller(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.worker = None
        self.init_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_status)
        self.timer.start(2000)
        self.refresh_status()
        self.append_log("> 控制器已就绪。端口 %d，项目：%s" % (PORT, self.cfg["project_dir"]))

    def init_ui(self):
        self.setWindowTitle("LibreTV 服务控制器")
        self.setMinimumWidth(620)
        self.setStyleSheet("""
            QWidget { font-family: 'Microsoft YaHei'; font-size: 10pt; }
            QGroupBox { font-weight: bold; margin-top: 8px; }
            QPushButton { padding: 6px 14px; }
            QTextEdit { font-family: Consolas; font-size: 9pt; }
        """)

        root = QVBoxLayout(self)

        # 配置区
        gb = QGroupBox("配置")
        form = QVBoxLayout(gb)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("项目目录："))
        self.dir_edit = QLineEdit(self.cfg["project_dir"])
        row1.addWidget(self.dir_edit)
        self.btn_browse = QPushButton("浏览…")
        self.btn_browse.clicked.connect(self.browse_dir)
        row1.addWidget(self.btn_browse)
        form.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("访问密码："))
        self.pwd_edit = QLineEdit(self.cfg["password"])
        self.pwd_edit.setEchoMode(QLineEdit.Password)
        row2.addWidget(self.pwd_edit)
        self.btn_show = QPushButton("显示")
        self.btn_show.setCheckable(True)
        self.btn_show.toggled.connect(self.toggle_pwd)
        row2.addWidget(self.btn_show)
        row2.addStretch()
        row2.addWidget(QLabel("端口：%d（固定）" % PORT))
        form.addLayout(row2)
        root.addWidget(gb)

        # 状态区
        status_box = QHBoxLayout()
        self.status_label = QLabel("● 已停止")
        self.status_label.setStyleSheet("color:#c62828; font-weight:bold; font-size:11pt;")
        status_box.addWidget(self.status_label)
        status_box.addStretch()
        self.link_label = QLabel('<a href="http://localhost:%d">http://localhost:%d</a>' % (PORT, PORT))
        self.link_label.setOpenExternalLinks(True)
        status_box.addWidget(self.link_label)
        root.addLayout(status_box)

        # 按钮区
        btn_box = QHBoxLayout()
        self.btn_start = QPushButton("启动服务")
        self.btn_start.clicked.connect(self.start_service)
        self.btn_stop = QPushButton("关闭服务")
        self.btn_stop.clicked.connect(self.stop_service)
        self.btn_open = QPushButton("打开浏览器")
        self.btn_open.clicked.connect(self.open_browser)
        self.btn_clear = QPushButton("清空日志")
        self.btn_clear.clicked.connect(self.clear_log)
        for b in (self.btn_start, self.btn_stop, self.btn_open, self.btn_clear):
            btn_box.addWidget(b)
        root.addLayout(btn_box)

        # 日志区
        root.addWidget(QLabel("运行日志："))
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        root.addWidget(self.log)

    # ---- 配置交互 ----
    def browse_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择项目目录", self.dir_edit.text())
        if d:
            self.dir_edit.setText(d)

    def toggle_pwd(self, checked):
        self.pwd_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.btn_show.setText("隐藏" if checked else "显示")

    def persist(self):
        self.cfg["project_dir"] = self.dir_edit.text().strip()
        self.cfg["password"] = self.pwd_edit.text()
        save_config(self.cfg)

    # ---- 服务控制 ----
    def append_log(self, text):
        self.log.append(text)
        self.log.moveCursor(QTextCursor.End)

    def refresh_status(self):
        running = is_port_open(PORT)
        if running:
            self.status_label.setText("● 运行中")
            self.status_label.setStyleSheet("color:#2e7d32; font-weight:bold; font-size:11pt;")
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
        else:
            self.status_label.setText("● 已停止")
            self.status_label.setStyleSheet("color:#c62828; font-weight:bold; font-size:11pt;")
            self.btn_start.setEnabled(True)
            self.btn_stop.setEnabled(False)

    def start_service(self):
        self.persist()
        if is_port_open(PORT):
            QMessageBox.information(self, "提示", "服务似乎已在运行（端口 %d 已监听）。" % PORT)
            return
        if not os.path.isdir(self.dir_edit.text().strip()):
            QMessageBox.warning(self, "错误", "项目目录不存在，请检查配置。")
            return
        self.worker = ServerWorker(self.dir_edit.text().strip(), self.pwd_edit.text())
        self.worker.log_signal.connect(self.append_log)
        self.worker.started_signal.connect(lambda: self.append_log("> 已发出启动信号。"))
        self.worker.ready_signal.connect(self.on_server_ready)
        self.worker.finished_signal.connect(self.on_worker_finished)
        self.worker.error_signal.connect(lambda msg: QMessageBox.warning(self, "错误", msg))
        self.worker.start()
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)

    def on_server_ready(self):
        self.append_log("> 服务已就绪，正在打开浏览器…")
        self.open_browser()

    def on_worker_finished(self):
        self.append_log("> 服务进程已退出。")
        self.worker = None
        self.refresh_status()

    def stop_service(self):
        self.append_log("> 正在关闭服务…")
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
        killed = kill_port_processes(PORT)
        if killed:
            self.append_log("> 已终止进程 PID: " + ", ".join(killed))
        else:
            self.append_log("> 未发现占用端口 %d 的进程。" % PORT)
        QTimer.singleShot(600, self.refresh_status)

    def open_browser(self):
        QDesktopServices.openUrl(QUrl("http://localhost:%d" % PORT))

    def clear_log(self):
        self.log.clear()

    def closeEvent(self, event):
        if self.worker is not None:
            reply = QMessageBox.question(
                self, "退出", "服务仍在运行，是否同时关闭服务？",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
            )
            if reply == QMessageBox.Cancel:
                event.ignore()
                return
            if reply == QMessageBox.Yes:
                self.stop_service()
        self.persist()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 10))
    w = Controller()
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
