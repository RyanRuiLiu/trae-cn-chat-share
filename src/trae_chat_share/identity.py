"""账号身份：当前登录、账号名与 UID 融合关系。"""
import glob
import json
import os
import re

from .constants import LOG_DIR

TIMESTAMP_DIR = re.compile(r"\d{8}T\d{6}$")
_DECODER = json.JSONDecoder()


def _parse_json(line):
    index = line.find("{")
    if index < 0:
        return None
    try:
        data, _end = _DECODER.raw_decode(line[index:])
        return data
    except json.JSONDecodeError:
        return None


def _log_directories(log_dir=None):
    root = log_dir or LOG_DIR
    directories = [
        path
        for path in glob.glob(os.path.join(root, "*"))
        if TIMESTAMP_DIR.search(path)
    ]
    directories.sort(key=os.path.getmtime, reverse=True)
    return directories


def _read_log(path):
    updates = []
    infos = []
    if not os.path.exists(path):
        return updates, infos
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if "updateUserInfo" in line:
                data = _parse_json(line)
                if data and data.get("userId"):
                    updates.append(str(data["userId"]))
            elif "getUserInfo" in line:
                data = _parse_json(line)
                result = (data or {}).get("Result") or {}
                if result.get("UserID"):
                    infos.append(result)
    return updates, infos


def login_info(log_dir=None):
    """返回当前登录信息：有效 UID、账号名、新 UID 与旧 UID。"""
    for directory in _log_directories(log_dir):
        updates, infos = _read_log(os.path.join(directory, "main.log"))
        if not updates and not infos:
            continue
        info = infos[-1] if infos else {}
        fusion = info.get("UIDFusionInfo") or {}
        uid = updates[-1] if updates else ""
        if not uid:
            uid = str(fusion.get("OldUID") or info.get("UserID") or "")
        if not uid:
            continue
        name = str(info.get("ScreenName") or "")
        if not name:
            name = account_names(log_dir).get(uid, "")
        return {
            "uid": uid,
            "name": name,
            "new_uid": str(
                fusion.get("NewUID") or info.get("UserID") or ""
            ),
            "old_uid": str(fusion.get("OldUID") or ""),
        }
    return {"uid": "", "name": "", "new_uid": "", "old_uid": ""}


def account_names(log_dir=None):
    """返回 UID 到账号名的映射，同时覆盖新旧 UID。"""
    names = {}
    directories = _log_directories(log_dir)
    for directory in reversed(directories):
        _updates, infos = _read_log(os.path.join(directory, "main.log"))
        for info in infos:
            name = str(info.get("ScreenName") or "")
            if not name:
                continue
            fusion = info.get("UIDFusionInfo") or {}
            for uid in (
                info.get("UserID"),
                fusion.get("OldUID"),
                fusion.get("NewUID"),
            ):
                if uid:
                    names[str(uid)] = name
    return names


def canonical_uid(uid, aliases):
    """把融合后的新 UID 归并到本地使用的旧 UID。"""
    return aliases.get(str(uid), str(uid))


def account_label(uid, name, duplicates=0):
    if not name:
        return uid
    if duplicates:
        return f"{name}（{uid[-4:]}）"
    return name
