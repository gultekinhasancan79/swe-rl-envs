"""The setup that this task ships. Nothing here is ever shown to the agent."""

from garage import Clean, Echo, Exit, Keep, Long, Rules, Size

RULES = Rules(
    long=Long(min=300),
    keep=Keep(spaces=4),
    size=Size(kind="van", spaces=2),
    exit=Exit(min=2),
    clean=Clean(stay=150, min=20),
    echo=Echo(period=90, pct=70, delay=2, more=1),
)
