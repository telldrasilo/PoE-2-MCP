"""Run the trusted adapter inside the portable release's Lua VM."""
import ctypes as c
import os
from pathlib import Path

os.environ.pop("CI", None)
dlls = os.add_dll_directory(os.getcwd())
lua = c.CDLL(str(Path("lua51.dll").resolve()))
lua.luaL_newstate.restype = c.c_void_p
lua.lua_tolstring.restype = c.c_char_p
state = c.c_void_p(lua.luaL_newstate())
lua.luaL_openlibs(state)
if lua.luaL_loadfile(state, b"../../../bridge.lua") or lua.lua_pcall(state, 0, 0, 0):
    raise SystemExit(lua.lua_tolstring(state, -1, None).decode(errors="replace"))
