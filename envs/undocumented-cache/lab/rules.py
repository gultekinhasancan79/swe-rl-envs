"""The setup that this task ships. Nothing here is ever shown to the agent."""

from cache import Echo, Expire, Flip, Large, Loyal, Rules, Share

RULES = Rules(
    large=Large(kb=12),
    expire=Expire(ms=12_000),
    share=Share(pct=70),
    loyal=Loyal(hits=3, rest=10_000),
    flip=Flip(last=15, pct=30),
    echo=Echo(period=5_000, share_pct=70, delay=2),
)
