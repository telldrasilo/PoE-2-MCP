"""Run from the repository root. Writes new example builds, never edits originals."""
import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def demo(session):
    await session.initialize()
    print([t.name for t in (await session.list_tools()).tools], flush=True)

    async def call(name, **args):
        response = await session.call_tool(name, args)
        if response.isError:
            raise RuntimeError(response.content[0].text)
        data = response.structuredContent
        return data.get("value", data)

    profile = "https://poe.ninja/poe2/builds/conquerorsofwraeclast/character/heygyus-0416/ResurrectEndlessFlame"
    monk = await call("import_build", source=profile, title="Ladder")
    print(monk, flush=True)
    copy = await call("edit_build", build_id=monk["build_id"], title="Level change",
                      level=int(monk["build"]["level"]) - 1)
    print(await call("compare", before=monk["build_id"], after=copy["build_id"],
                     stats=["Life", "CombinedDPS", "Mana"]), flush=True)
    print(await call("game_data", kind="gems", query="SparkPlayer"), flush=True)
    caster = await call("edit_build", title="Spark demo", class_name="Sorceress",
                        ascendancy="Stormweaver", level=55, allocate=[44871], specialization=2,
                        weapon_set=2, main_group=1, config={"conditionMoving": True},
                        groups=[{"gems": [{"skill_id": "SparkPlayer", "level": 5}]}],
                        equip={"Ring 1": "Rarity: RARE\nLab Loop\nIron Ring\nImplicits: 0\n+100 to maximum Life\n+60 to Intelligence"})
    print(caster, flush=True)
    key = caster["build_id"]
    for path in ["Tree", "Skills", "Items/Item", "Items/ItemSet/Slot[@name='Ring 1']", "Config/ConfigSet/Input"]:
        print((await call("inspect_build", build_id=key, path=path))["text"][:900], flush=True)
    print(await call("calculate", build_id=key, mode="CALCS", detail="sources", mod="Life"), flush=True)
    bare = await call("edit_build", title="No ring", build_id=key, equip={"Ring 1": None})
    print(await call("compare", before=bare["build_id"], after=key, stats=["Life", "Int"]), flush=True)
    code = ""
    while True:
        export = await call("export_build", build_id=key, offset=len(code))
        code += export["text"]
        if export["next"] is None:
            break
    again = await call("import_build", title="Reopened", source=code)
    print("Round trip", again, flush=True)
    assert again["stats"] == caster["stats"] and again["skill"] == caster["skill"]


async def main():
    server = StdioServerParameters(command=sys.executable, args=["server.py", "--stdio"])
    async with stdio_client(server) as (r, w), ClientSession(r, w) as session:
        await demo(session)


if __name__ == "__main__":
    asyncio.run(main())
