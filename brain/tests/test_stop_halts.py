import threading
import time

from solus_brain.desktop import FakeDesktop
from solus_brain.killswitch import KillSwitch
from solus_brain.models import MockModel
from solus_brain.planner import PlannerLoop


class SlowDesktop(FakeDesktop):
    def click(self, x: int, y: int, button: str = "left") -> None:
        time.sleep(0.08)
        super().click(x, y, button)


def test_stop_at_50ms_prevents_further_actions():
    desktop = SlowDesktop()
    kill = KillSwitch()
    replies = [
        (
            '{"steps":['
            '{"kind":"click","target":"OK"},'
            '{"kind":"click","target":"OK"},'
            '{"kind":"click","target":"OK"},'
            '{"kind":"click","target":"OK"},'
            '{"kind":"done"}]}'
        ),
        '{"proceed": true}',
        '{"proceed": true}',
        '{"proceed": true}',
        '{"proceed": true}',
    ]
    loop = PlannerLoop(
        desktop,
        MockModel(replies),
        planner_model="grok-4.5",
        fast_model="grok-4.20-0309-non-reasoning",
        dry_run=False,
        confirm=lambda _a, _r: True,
        kill=kill,
    )

    def stopper() -> None:
        time.sleep(0.05)
        kill.trigger("test stop")

    threading.Thread(target=stopper, daemon=True).start()
    result = loop.run("press the OK button on the dialog")
    assert result.stopped is True
    assert len(desktop.clicks) < 4
