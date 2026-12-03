"""Trae CN 进程检测、等待与启动。"""
import os
import subprocess
import time


def trae_pids():
    try:
        out = subprocess.check_output(
            [
                "tasklist",
                "/FI",
                "IMAGENAME eq Trae CN.exe",
                "/FO",
                "CSV",
                "/NH",
            ],
            text=True,
            errors="replace",
            timeout=10,
        )
    except Exception:
        return []
    pids = []
    for line in out.splitlines():
        fields = [x.strip('"') for x in line.strip().split('","')]
        if len(fields) >= 2 and fields[0].lower().startswith("trae cn"):
            try:
                pids.append(int(fields[1]))
            except ValueError:
                pass
    return pids


def wait_for_exit(timeout):
    start = time.time()
    while True:
        pids = trae_pids()
        if not pids:
            return
        if time.time() - start > timeout:
            raise TimeoutError(
                f"等待 {timeout} 秒后 Trae CN 仍在运行: {pids}"
            )
        time.sleep(2)


def close_trae(timeout=60):
    """请求 Trae CN 正常关闭并等待退出。"""
    if not trae_pids():
        return True
    script = (
        "Get-Process -Name 'Trae CN' -ErrorAction SilentlyContinue "
        "| Where-Object { $_.MainWindowHandle -ne 0 } "
        "| ForEach-Object { [void]$_.CloseMainWindow() }"
    )
    try:
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except Exception:
        pass
    try:
        wait_for_exit(timeout)
    except TimeoutError:
        return False
    return True


def find_trae_exe():
    """查找 Trae CN 可执行文件。"""
    candidates = []
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        candidates.append(
            os.path.join(local, "Programs", "Trae CN", "Trae CN.exe")
        )
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(key, "")
        if base:
            candidates.append(
                os.path.join(base, "Trae CN", "Trae CN.exe")
            )
    for path in candidates:
        if os.path.isfile(path):
            return path
    return ""


def launch_trae():
    """启动 Trae CN，成功返回 True。"""
    exe = find_trae_exe()
    if not exe:
        return False
    try:
        subprocess.Popen([exe], cwd=os.path.dirname(exe))
    except OSError:
        return False
    return True
