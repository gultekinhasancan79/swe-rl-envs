"""The setup that this task ships. Nothing here is ever shown to the agent."""

from heater import Door, Drop, Rules, Run, Spike, Tired, Wary

RULES = Rules(
    door=Door(s=60),
    run=Run(s=240),
    drop=Drop(tenths=10, s=90),
    spike=Spike(tenths=40),
    tired=Tired(period=900, pct=60, delay=2, tenths=12),
    wary=Wary(over=3, under=16),
)
