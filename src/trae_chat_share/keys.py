"""数据库密钥：读取、校验与从进程内存扫描。"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import subprocess

from .crypto import (
    HMAC_SZ,
    PAGE_SZ,
    SALT_SZ,
    derive_mac_key,
    page_hmac,
    read_page1,
)

kernel32 = ctypes.windll.kernel32
MEM_COMMIT = 0x1000
READABLE = {0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80}
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010


class _MemoryInfo(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_uint64),
        ("AllocationBase", ctypes.c_uint64),
        ("AllocationProtect", wt.DWORD),
        ("_pad1", wt.DWORD),
        ("RegionSize", ctypes.c_uint64),
        ("State", wt.DWORD),
        ("Protect", wt.DWORD),
        ("Type", wt.DWORD),
        ("_pad2", wt.DWORD),
    ]


def load_key(path):
    """从 JSON 文件读取十六进制密钥。"""
    with open(path, "r", encoding="utf-8") as f:
        return bytes.fromhex(json.load(f)["enc_key"])


def key_matches_page1(key, page1):
    mac_key = derive_mac_key(key, page1[:SALT_SZ])
    return page_hmac(mac_key, page1, 1) == page1[PAGE_SZ - HMAC_SZ:]


def key_matches_db(key, db_path):
    return key_matches_page1(key, read_page1(db_path))


def _run(command, timeout=10):
    return subprocess.check_output(
        command, text=True, errors="replace", timeout=timeout
    )


def find_agent_pid():
    """返回加载 ai_agent.dll 或 harness.dll 的 Trae CN 进程 PID。"""
    try:
        out = _run(
            [
                "tasklist",
                "/FI",
                "IMAGENAME eq Trae CN.exe",
                "/FO",
                "CSV",
                "/NH",
            ]
        )
    except Exception:
        return None
    candidates = []
    for line in out.splitlines():
        fields = [x.strip('"') for x in line.strip().split('","')]
        if len(fields) >= 5 and fields[0].lower().startswith("trae cn"):
            try:
                memory = int(
                    fields[4].replace(",", "").replace(" K", "").strip()
                    or "0"
                )
                candidates.append((int(fields[1]), memory))
            except ValueError:
                continue
    candidates.sort(key=lambda item: item[1], reverse=True)
    for pid, _memory in candidates:
        try:
            modules = _run(
                [
                    "tasklist",
                    "/FI",
                    f"PID eq {pid}",
                    "/M",
                    "/FO",
                    "CSV",
                    "/NH",
                ]
            ).lower()
        except Exception:
            continue
        if "ai_agent" in modules or "harness" in modules:
            return pid
    for pid, _memory in candidates:
        script = (
            f"Get-Process -Id {pid} -ErrorAction SilentlyContinue "
            "| ForEach-Object { $_.Modules | Where-Object { "
            "$_.ModuleName -in @('ai_agent.dll','harness.dll') } | "
            "Select-Object -First 1 -ExpandProperty ModuleName }"
        )
        try:
            out = _run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                timeout=20,
            )
        except Exception:
            continue
        if out.strip():
            return pid
    return None


def _read_memory(handle, address, size):
    buffer = ctypes.create_string_buffer(size)
    read = ctypes.c_size_t(0)
    ok = kernel32.ReadProcessMemory(
        handle,
        ctypes.c_uint64(address),
        buffer,
        size,
        ctypes.byref(read),
    )
    return buffer.raw[:read.value] if ok else None


def _memory_regions(handle):
    regions = []
    address = 0
    info = _MemoryInfo()
    while address < 0x7FFFFFFFFFFF:
        if kernel32.VirtualQueryEx(
            handle,
            ctypes.c_uint64(address),
            ctypes.byref(info),
            ctypes.sizeof(info),
        ) == 0:
            break
        readable = (
            info.State == MEM_COMMIT
            and info.Protect in READABLE
            and 0 < info.RegionSize < 500 * 1024 * 1024
        )
        if readable:
            regions.append((info.BaseAddress, info.RegionSize))
        next_address = info.BaseAddress + info.RegionSize
        if next_address <= address:
            break
        address = next_address
    return regions


def _scan_memory(handle, regions, page1):
    salt_hex = page1[:SALT_SZ].hex()
    patterns = (
        re.compile(rb"x'([0-9a-fA-F]{64,192})'"),
        re.compile(rb"'([0-9a-fA-F]{64})'"),
        re.compile(rb"([0-9a-fA-F]{64})"),
    )
    for base, size in regions:
        data = _read_memory(handle, base, size)
        if not data:
            continue
        for pattern in patterns:
            for match in pattern.finditer(data):
                text = match.group(1).decode()
                if len(text) == 96:
                    key_hex, salt_hex_found = text[:64], text[64:]
                elif len(text) == 64:
                    key_hex, salt_hex_found = text, salt_hex
                elif len(text) > 96 and len(text) % 2 == 0:
                    key_hex, salt_hex_found = text[:64], text[-32:]
                else:
                    continue
                if salt_hex_found != salt_hex:
                    continue
                key = bytes.fromhex(key_hex)
                if key_matches_page1(key, page1):
                    return key
    return None


def capture_key(db_path, key_file):
    """从 Trae CN 进程内存扫描密钥，校验后保存到 key_file。"""
    page1 = read_page1(db_path)
    pid = find_agent_pid()
    if not pid:
        raise RuntimeError(
            "未找到加载 ai_agent.dll 或 harness.dll 的 Trae CN 进程"
        )
    handle = kernel32.OpenProcess(
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid
    )
    if not handle:
        raise RuntimeError(f"无法读取进程内存，PID={pid}")
    try:
        regions = _memory_regions(handle)
        print(
            f"[*] 正在扫描进程 PID={pid} 的内存"
            f"（{len(regions)} 个区域）..."
        )
        key = _scan_memory(handle, regions, page1)
    finally:
        kernel32.CloseHandle(handle)
    if not key:
        raise RuntimeError("未在进程内存中找到可用的数据库密钥")
    folder = os.path.dirname(os.path.abspath(key_file))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(key_file, "w", encoding="utf-8") as f:
        json.dump(
            {
                "db_path": db_path,
                "salt": page1[:SALT_SZ].hex(),
                "enc_key": key.hex(),
            },
            f,
            indent=2,
        )
    print("[+] 密钥获取成功")
    return key
