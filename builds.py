"""Shared PoB builds, share format and native XML edits."""
import base64
import binascii
import html
import os
from pathlib import Path
import re
import stat
from urllib.parse import parse_qs, urlencode, urlsplit, unquote
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid
import xml.etree.ElementTree as ET
import zlib

from defusedxml.ElementTree import fromstring

BASE = Path(__file__).resolve().parent
INBOX = BASE / "builds/inbox"
ORIGINALS = BASE / "builds/originals"
LIBRARY_PATH = BASE / ".local/builds-path.txt"
LIBRARY = BASE / "builds"
if LIBRARY_PATH.exists():
    LIBRARY = Path(LIBRARY_PATH.read_text(encoding="utf-8-sig").strip())
    if not LIBRARY.is_absolute() or not LIBRARY.is_dir():
        raise ValueError("Set .local/builds-path.txt to an existing absolute PoB folder")
LIMIT = 16 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def ninja(path):
    request = Request("https://poe.ninja/poe2/" + path, headers={"User-Agent": "PoE-2-MCP/1"})
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        buf = response.read(LIMIT + 1)
    if len(buf) > LIMIT:
        raise ValueError("Oversized response")
    return buf.decode("utf-8").strip()


def share(url):
    # BuildSiteTools.lua expands pob2://poeninja/... to /poe2/pob/raw/...
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    query = parse_qs(parts.query)
    if parts.scheme == "https" and parts.netloc == "poe.ninja":
        path = re.sub(r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?poe2/", "/", path)
        profile = re.fullmatch(r"/builds/([\w-]+)/character/([^/]+)/([^/]+)", path)
        if profile:
            league, account, name = profile.groups()
            page = html.unescape(ninja("builds/" + league))
            snapshot = re.search(r'"snapshotName":\[0,"([\w-]+)"\]', page)
            if not snapshot:
                raise ValueError("No league snapshot found")
            query.update(overview=[snapshot[1]], account=[unquote(account)], name=[unquote(name)])
            path = "/overview/code"
        elif path.startswith("/pob/"):
            path = path.removeprefix("/pob").removeprefix("/raw")
        else:
            raise ValueError("Expected PoE2 character or share URL")
    elif (parts.scheme, parts.netloc) != ("pob2", "poeninja"):
        raise ValueError("Only poe.ninja PoE2 links are supported")
    if path == "/overview/code":
        keys = ["account", "name", "overview"]
        if "timeMachine" in query:
            keys.append("timeMachine")
        path += "?" + urlencode({k: query[k][0] for k in keys})
    elif not re.fullmatch(r"/[A-Za-z0-9_-]+", path):
        raise ValueError("Invalid share ID")
    return ninja("pob/raw" + path)


def parse(xml):
    if len(xml) > LIMIT:
        raise ValueError("Build too large")
    root = fromstring(xml.decode("utf-8-sig"), forbid_dtd=True)
    if root.tag != "PathOfBuilding2" or len(root.findall("Build")) != 1:
        raise ValueError("Expected PoE2 build XML (PathOfBuilding2)")
    return root


def decode(source):
    source = source.strip().lstrip("\ufeff")
    if len(source) > LIMIT:
        raise ValueError("Input too large")
    if source.startswith(("https://", "pob2://")):
        try:
            source = share(source)
        except Exception as exc:
            raise ValueError(f"{exc}. Paste the profile's Import Code for Path of Building instead.") from exc
    if source.startswith("<"):
        xml = source.encode()
    else:
        raw = "".join(source.split())
        try:
            packed = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
            decoder = zlib.decompressobj(wbits=47)
            xml = decoder.decompress(packed, LIMIT + 1)
        except (binascii.Error, zlib.error) as exc:
            raise ValueError("Invalid PoB code. Use the complete native code or XML.") from exc
        if not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid or oversized PoB code")
    parse(xml)
    return xml


def code(xml):
    return base64.urlsafe_b64encode(zlib.compress(xml)).decode()


def check_part(name):
    if (not name.strip() or name.endswith((" ", ".")) or re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
            or re.fullmatch(r"(?i:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[\d¹²³])", name.partition(".")[0].rstrip())):
        raise ValueError("Use relative library names separated by '/'")


def linked(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def allowed_folder(path):
    return not linked(path) and path.resolve() not in (INBOX.resolve(), ORIGINALS.resolve())


def library_folder(folder):
    path = LIBRARY
    if folder:
        for part in folder.split("/"):
            check_part(part)
            path /= part
            if not allowed_folder(path):
                raise ValueError("Linked and internal folders are not available")
    return path


def library_entries():
    builds, folders = [], []
    for base, dirs, files in os.walk(LIBRARY):
        parent = Path(base)
        dirs[:] = [d for d in dirs if allowed_folder(parent / d)]
        folders.extend((parent / d).relative_to(LIBRARY).as_posix() for d in dirs)
        for name in files:
            file = parent / name
            if file.suffix.lower() == ".xml" and not linked(file) and file.is_file():
                builds.append(file)
    builds.sort(key=lambda f: -f.stat().st_mtime)
    return [f.relative_to(LIBRARY).with_suffix("").as_posix() for f in builds], sorted(folders)


def read(name, folder=LIBRARY):
    subdir, sep, stem = name.rpartition("/")
    check_part(stem)
    if sep:
        if not subdir or folder == INBOX:
            raise ValueError("Invalid build ID")
        parent = library_folder(subdir)
        if folder == LIBRARY:
            folder = parent
    file = folder / (stem + ".xml")
    if linked(file) or file.resolve().parent != folder.resolve() or not file.is_file() or file.stat().st_size > LIMIT:
        raise ValueError("Invalid local file")
    xml = file.read_bytes()
    parse(xml)
    return xml


def store(xml, title, original=None, folder=""):
    parse(xml)
    slug = re.sub(r"[^\w -]", "_", title).strip()[:70]
    key = (slug or "build") + "-" + uuid.uuid4().hex[:12]
    target = library_folder(folder)
    target.mkdir(parents=True, exist_ok=True)
    if original is not None:
        ORIGINALS.mkdir(parents=True, exist_ok=True)
        with (ORIGINALS / (key + ".xml")).open("xb") as f:
            f.write(original)
    with (target / (key + ".xml")).open("xb") as f:
        f.write(xml)
    return (target / key).relative_to(LIBRARY).as_posix()


def active(root, section, kind):
    container = root.find(section)
    key = container.get("active" + kind, "1")
    return next(e for e in container.findall(kind) if e.get("id") == key)


def inputs(parent, values):
    for name, value in values.items():
        for old in parent.findall("Input"):
            if old.get("name") == name:
                parent.remove(old)
        if value is not None:
            field = {bool: "boolean", str: "string", int: "number", float: "number"}[type(value)]
            ET.SubElement(parent, "Input", name=name, **{field: str(value).lower() if field == "boolean" else str(value)})


def modify(xml, level=None, weapon_set=None, main_group=None, config=None, equip=None, groups=None, patches=None):
    root = parse(xml)
    build = root.find("Build")
    if level is not None:
        build.attrib.update(level=str(level), characterLevelAutoMode="false")
    if config:
        inputs(active(root, "Config", "ConfigSet"), config)
    if equip or weapon_set:
        items = root.find("Items")
        current = active(root, "Items", "ItemSet")
        if weapon_set:
            for element in (items, current):
                element.set("weaponSet", str(weapon_set))
        for slot, text in (equip or {}).items():
            target = next((s for s in current.findall("Slot") if s.get("name") == slot), None)
            if target is None:
                raise ValueError(f"Unknown slot {slot}. Inspect Items/ItemSet/Slot")
            ident = 0
            if text:
                ident = 1 + max((int(e.get("id")) for e in items.findall("Item")), default=0)
                item = ET.Element("Item", id=str(ident))
                item.text = "\n" + text.strip() + "\n"
                items.insert(0, item)
            target.set("itemId", str(ident))
    if groups:
        current = active(root, "Skills", "SkillSet")
        for group in groups:
            skill = ET.SubElement(current, "Skill", enabled="true", label=group.label,
                                  includeInFullDPS=str(group.full_dps).lower(),
                                  **{f"set{i}": str(i in group.sets).lower() for i in (1, 2, 3)})
            for gem in group.gems:
                ET.SubElement(skill, "Gem", skillId=gem.skill_id, level=str(gem.level),
                              quality=str(gem.quality), enabled=str(gem.enabled).lower(), count="1")
    if main_group:
        build.set("mainSocketGroup", str(main_group))
        inputs(root.find("Calcs"), {"skill_number": main_group})
    for op in patches or []:
        matches = root.findall(op.path) if op.path != "." else [root]
        if len(matches) != 1:
            raise ValueError(f"{op.path}: expected one element, got {len(matches)}")
        target = matches[0]
        if op.delete:
            next(p for p in root.iter() if target in p).remove(target)
            continue
        for k, v in op.attrs.items():
            if not re.fullmatch(r"[A-Za-z_][\w.-]*", k):
                raise ValueError("Invalid attribute")
            if v is None:
                target.attrib.pop(k, None)
            else:
                target.set(k, v)
        if op.text is not None:
            target.text = op.text
        if op.append_xml:
            target.append(fromstring(op.append_xml, forbid_dtd=True))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
