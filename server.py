"""Minimal PoE2 MCP adapter. No game calculations in Python."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zlib

LIMIT = 16 * 1024 * 1024
BRIDGE = Path(__file__).with_name('bridge.lua').resolve()
LOCK = threading.Lock()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def decode_source(source: str) -> bytes:
    source = source.strip()
    if len(source) > LIMIT:
        raise ValueError('Input too large')
    match = re.fullmatch(r'https://poe\.ninja/(?:[a-z]{2}/)?poe2/pob/([A-Za-z0-9_-]+)', source)
    if match:
        # Same raw share endpoint as upstream BuildSiteTools.lua v0.25.0.
        url = 'https://poe.ninja/poe2/pob/raw/' + match[1]
        request = urllib.request.Request(url, headers={'User-Agent': 'PoE2-MCP-Starter/0.1'})
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError('Share response too large')
        source = body.decode('utf-8').strip()
    if source.startswith(('http://', 'https://')):
        raise ValueError('Use a poe.ninja PoE2 /pob/ share URL, or paste the native PoB code/XML. Character profile URLs are not yet supported.')
    if source.startswith('<'):
        xml = source.encode('utf-8')
    else:
        compressed = base64.b64decode(source + '=' * (-len(source) % 4), altchars=b'-_', validate=True)
        decoder = zlib.decompressobj(wbits=47)
        xml = decoder.decompress(compressed, LIMIT + 1)
        if not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid or oversized PoB code')
    if len(xml) > LIMIT:
        raise ValueError('Build XML too large')
    if b'<!DOCTYPE' in xml.upper() or b'<!ENTITY' in xml.upper():
        raise ValueError('Unexpected XML declaration')
    root = ET.fromstring(xml)
    if root.tag != 'PathOfBuilding2' or root.find('Build') is None:
        raise ValueError('Expected native PoE2 build XML')
    return xml


def encode_code(xml: bytes) -> str:
    return base64.urlsafe_b64encode(zlib.compress(xml)).decode('ascii')


def calculate(xml: bytes = b'') -> dict:
    root = Path(os.environ['POB2_PATH']).resolve()
    if not (root / 'src' / 'HeadlessWrapper.lua').is_file():
        raise RuntimeError('POB2_PATH must point to the upstream repository root')
    env = os.environ.copy()
    env.pop('CI', None)
    env['LUA_PATH'] = str(root / 'runtime/lua/?.lua') + ';' + str(root / 'runtime/lua/?/init.lua') + ';;'
    with LOCK:
        result = subprocess.run([os.environ.get('LUAJIT', 'luajit'), str(BRIDGE)], cwd=root / 'src',
                                input=xml, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
    lines = [line for line in result.stdout.splitlines() if line.startswith(b'MCP_RESULT:')]
    if result.returncode != 0 or len(lines) != 1:
        logs = (result.stderr + b'\n' + result.stdout)[-5000:].decode('utf-8', errors='replace')
        raise RuntimeError('Native PoB calculation failed:\n' + logs)
    data = json.loads(lines[0][len(b'MCP_RESULT:'):])
    data['engine_revision'] = subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip()
    return data


def inspect_build(source: str, stat_filter: str = '', section: str = '') -> dict:
    """Calculate a native PoE2 share code/XML or poe.ninja /pob/ share link. Optional stat substring and native XML section (Items, Skills, Tree, Config...)."""
    data = calculate(decode_source(source))
    root = ET.fromstring(data['xml'])
    stats = data['stats']
    if stat_filter:
        stats = {k: v for k, v in stats.items() if stat_filter.casefold() in k.casefold()}
    result = {'engine_revision': data['engine_revision'], 'build': root.find('Build').attrib,
              'sections': [e.tag for e in root], 'stats': stats}
    if section:
        element = root.find('./' + section) if re.fullmatch(r'[A-Za-z0-9_]+', section) else None
        if element is None:
            raise ValueError('Unknown native XML section')
        result['section_xml'] = ET.tostring(element, encoding='unicode')
    return result


def new_build() -> dict:
    """Create a blank native PoE2 build and return its importable share code."""
    data = calculate()
    return {'engine_revision': data['engine_revision'], 'code': encode_code(data['xml'].encode('utf-8'))}


def export_build(source: str) -> dict:
    """Load and export through native PoB SaveDB, returning a share code."""
    data = calculate(decode_source(source))
    return {'engine_revision': data['engine_revision'], 'code': encode_code(data['xml'].encode('utf-8'))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['serve', 'new', 'inspect'], default='serve', nargs='?')
    parser.add_argument('source', nargs='?')
    args = parser.parse_args()
    if args.command == 'serve':
        from mcp.server.fastmcp import FastMCP
        mcp = FastMCP('PoE2 MCP', host='127.0.0.1', port=8000)
        mcp.tool()(inspect_build)
        mcp.tool()(new_build)
        mcp.tool()(export_build)
        mcp.run(transport='streamable-http')
    elif args.command == 'new':
        print(json.dumps(new_build(), ensure_ascii=False))
    else:
        if not args.source:
            parser.error('inspect requires a URL or code')
        print(json.dumps(inspect_build(args.source), ensure_ascii=False))


if __name__ == '__main__':
    main()
