"""The setup that this task ships. Nothing here is ever shown to the agent."""

from printer import Crowd, Echo, Hurry, Limit, Rest, Rules, Setup

RULES = Rules(
    limit=Limit(pages=40),
    hurry=Hurry(s=20),
    setup=Setup(s=5),
    rest=Rest(jobs=18, s=20),
    crowd=Crowd(more=4),
    echo=Echo(period=120, pct=75, delay=2, s=30),
)
