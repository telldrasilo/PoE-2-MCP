"""Windows setup. Requires Python x64, Git and the system curl.exe."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"
CURRENT = LOCAL / "current"
PREVIOUS = LOCAL / "previous"
PY = ROOT / ".venv/Scripts/python.exe"
POB = "PathOfBuildingCommunity/PathOfBuilding-PoE2"
TUNNEL = LOCAL / "tunnel-client.exe"
TUNNEL_ID = LOCAL / "tunnel-id"
PORT = 49182
MCP_URL = f"http://127.0.0.1:{PORT}/mcp"


def call(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def download(url, file=None):
    args = ["curl.exe", "-fsSL", "--retry", "3", "--proto", "=https", "--max-time", "900", url]
    if file:
        call(*args, "-o", file)
    else:
        return json.loads(subprocess.check_output(args))


def release(repo, tag=None):
    if tag and not re.fullmatch(r"v[0-9.]+", tag):
        raise ValueError("Expected vX.Y.Z")
    suffix = "tags/" + tag if tag else "latest"
    return download(f"https://api.github.com/repos/{repo}/releases/{suffix}")


def unpack(info, asset, folder, member=None):
    entry = next(a for a in info["assets"] if a["name"] == asset)
    print("Downloading", asset, info["tag_name"], flush=True)
    with tempfile.TemporaryDirectory(dir=LOCAL) as scratch:
        file = Path(scratch) / "release.zip"
        download(entry["browser_download_url"], file)
        with file.open("rb") as f:
            if "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() != entry["digest"]:
                raise ValueError("Release checksum mismatch")
        with zipfile.ZipFile(file) as z:
            z.extractall(folder, [member] if member else None)


def check(tag):
    call(PY, "server.py", "--check", env={**os.environ, "POB_RELEASE": tag})


def version(file):
    return file.read_text().strip() if file.exists() else None


def remember(file, value):
    tmp = file.with_suffix(".tmp")
    tmp.write_text(value, encoding="ascii")
    tmp.replace(file)


def activate(tag):
    if not tag:
        raise ValueError("No previous release")
    check(tag)
    current = version(CURRENT)
    if tag != current:
        if current:
            remember(PREVIOUS, current)
        remember(CURRENT, tag)
    print("Active PoB:", tag)


def update_pob(tag=None):
    info = release(POB, tag)
    tag = info["tag_name"]
    if not re.fullmatch(r"v[0-9.]+", tag):
        raise ValueError("Unexpected official tag")
    folder = LOCAL / "pob" / tag
    if not folder.exists():
        folder.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder.parent) as work:
            candidate = Path(work) / "portable"
            unpack(info, "PathOfBuildingCommunity-PoE2-Portable.zip", candidate)
            for file in ("HeadlessWrapper.lua", "_SimpleGraphic.def.lua"):
                download(f"https://raw.githubusercontent.com/{POB}/{tag}/src/{file}", candidate / file)
            candidate.rename(folder)
    activate(tag)


def client():
    info = release("openai/tunnel-client")
    unpack(info, f"tunnel-client-{info['tag_name']}-windows-amd64.zip", LOCAL, "tunnel-client.exe")


def install():
    if not PY.exists():
        call(sys.executable, "-m", "venv", ".venv")
    call(PY, "-m", "pip", "install", "-q", "-r", "requirements.txt")
    (ROOT / "builds/inbox").mkdir(parents=True, exist_ok=True)
    if CURRENT.exists():
        check(version(CURRENT))
    else:
        update_pob()
    if not TUNNEL.exists():
        client()


def tunnel():
    from tunnel import client_args, read_key, validate_id

    ident = validate_id(version(TUNNEL_ID) or input("OpenAI tunnel ID: ").strip())
    remember(TUNNEL_ID, ident)
    key = read_key(ident) or os.environ.get("CONTROL_PLANE_API_KEY") or getpass.getpass("Tunnel runtime key (hidden): ")
    args, env = client_args(ident, key)
    call(TUNNEL, "doctor", *args, "--explain", env=env)
    call(TUNNEL, "run", *args, env=env)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["install", "start", "check", "status", "pob", "rollback",
                                            "update", "client", "tunnel", "launch", "shortcut"])
    parser.add_argument("--tag", help="official PoB tag for pob command")
    args = parser.parse_args()
    os.chdir(ROOT)
    LOCAL.mkdir(exist_ok=True)
    match args.command:
        case "install": install()
        case "start": call(PY, "server.py")
        case "check": check(version(CURRENT))
        case "status":
            print("Active:", version(CURRENT), "previous:", version(PREVIOUS))
            print("Available:", release(POB)["tag_name"])
        case "pob": update_pob(args.tag)
        case "rollback": activate(version(PREVIOUS))
        case "client": client()
        case "tunnel" | "shortcut":
            if Path(sys.prefix) != ROOT / ".venv":
                call(PY, "manage.py", args.command)
            elif args.command == "shortcut":
                from launcher import shortcut
                shortcut()
            else:
                tunnel()
        case "launch":
            subprocess.Popen([PY.with_name("pythonw.exe"), ROOT / "launcher.py"], cwd=ROOT)
        case "update":
            branch = subprocess.check_output(["git", "branch", "--show-current"]).decode().strip()
            if not branch:
                raise ValueError("Switch back to your deployment branch first")
            if subprocess.check_output(["git", "status", "--porcelain"]):
                raise ValueError("Commit or stash local changes first")
            old = subprocess.check_output(["git", "rev-parse", "HEAD"])
            call("git", "pull", "--ff-only", "origin", branch)
            if old != subprocess.check_output(["git", "rev-parse", "HEAD"]):
                remember(LOCAL / "previous-mcp", old.decode().strip())
            call(sys.executable, "manage.py", "install")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
