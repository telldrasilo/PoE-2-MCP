"""Local Windows credentials for the official OpenAI tunnel client."""
import os
import re

import pywintypes
import win32cred
import winerror

from manage import MCP_URL


def validate_id(ident):
    if not re.fullmatch(r"tunnel_[a-zA-Z0-9_-]{1,200}", ident):
        raise ValueError("Укажите ID туннеля в формате tunnel_…")
    return ident


def target(ident):
    return "PoE-2-MCP/" + validate_id(ident)


def read_key(ident):
    try:
        entry = win32cred.CredRead(target(ident), win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error as exc:
        if exc.winerror == winerror.ERROR_NOT_FOUND:
            return None
        raise
    return entry["CredentialBlob"].decode("utf-16-le")


def save_key(ident, key):
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise ValueError("Проверьте ключ. Нужна одна строка без пробелов.")
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC,
        "TargetName": target(ident),
        "UserName": ident,
        "CredentialBlob": key,
        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
    }, 0)


def delete_key(ident):
    win32cred.CredDelete(target(ident), win32cred.CRED_TYPE_GENERIC)


def client_args(ident, key):
    args = ["--control-plane.tunnel-id", validate_id(ident),
            "--control-plane.base-url", "https://api.openai.com",
            "--control-plane.api-key", "env:CONTROL_PLANE_API_KEY",
            "--health.listen-addr", "127.0.0.1:0", "--mcp.server-url", MCP_URL]
    return args, {**os.environ, "CONTROL_PLANE_API_KEY": key}
