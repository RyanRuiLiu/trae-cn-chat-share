"""Trae CN 进程检测与等待。"""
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
