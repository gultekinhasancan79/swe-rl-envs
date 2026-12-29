"""The setup that this task ships. Nothing here is ever shown to the agent."""

from gateway import Idle, Mix, Rules, Shed, Slow, Urgent

RULES = Rules(
    urgent=Urgent(limit_kb=24, small_pct=50, large_pct=200),
    slow=Slow(enter=80, leave=30, rate=2),
    shed=Shed(rush=8, dropped_pct=40, span=1_000),
    mix=Mix(period=6_000, share_pct=70, delay=2, pct=200),
    idle=Idle(gap=4_000, units=6),
)
