import os
from pathlib import Path
from bridge.tui import BridgeApp
from tests.conftest import run, spec

def test_render_operator_scene(make_bridge):
    b=make_bridge(verify_sandbox="none")
    run(b.create_task(spec(objective="Investigate API timeout across checkout workflows")))
    run(b.create_task(spec(objective="Verify project artifact layout across feature modules")))
    run(b.create_task(spec(objective="Improve account recovery for paused provider session")))
    out=Path(os.environ["AOK_TUI_CAPTURE"])
    out.mkdir(parents=True,exist_ok=True)
    async def drive(size, name):
        app=BridgeApp(b)
        async with app.run_test(size=size) as pilot:
            await app.workers.wait_for_complete()
            await pilot.pause()
            (out/f"{name}-tasks.svg").write_text(app.export_screenshot(title=f"AOK {name} tasks"))
            await pilot.press("f2")
            await pilot.pause()
            (out/f"{name}-detail.svg").write_text(app.export_screenshot(title=f"AOK {name} detail"))
            await pilot.press("f3")
            await pilot.pause()
            (out/f"{name}-accounts.svg").write_text(app.export_screenshot(title=f"AOK {name} accounts"))
            await pilot.press("s")
            await pilot.pause()
            (out/f"{name}-settings.svg").write_text(app.export_screenshot(title=f"AOK {name} settings"))
    run(drive((80,24),"compact"))
    run(drive((160,45),"wide"))
