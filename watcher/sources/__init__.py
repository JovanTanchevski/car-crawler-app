from typing import Dict

from .autoscout24_ch import AutoScout24ChSource
from .base import Source
from .kleinanzeigen import KleinanzeigenSource
from .mobile_de import MobileDeSource

SOURCES: Dict[str, Source] = {
    source.name: source
    for source in (AutoScout24ChSource(), MobileDeSource(), KleinanzeigenSource())
}


def get_source(name: str) -> Source:
    if name not in SOURCES:
        raise KeyError(f"Unknown source '{name}'. Available: {', '.join(sorted(SOURCES))}")
    return SOURCES[name]
