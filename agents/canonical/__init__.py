"""Les agents métier canoniques de T.E.S.S.

Les modules historiques restent importables pour compatibilité, mais ne sont
plus enregistrés par le bootstrap de production. Un agent métier coordonne une
capacité; il ne possède ni connexion directe à une base externe ni secret.
"""

from .agents import (
    BANK_AGENT,
    CALL_AGENT,
    CITY_AGENT,
    MARKET_AGENT,
    SUPPORT_AGENT,
    CANONICAL_AGENTS,
)

__all__ = [
    "BANK_AGENT",
    "CALL_AGENT",
    "CITY_AGENT",
    "MARKET_AGENT",
    "SUPPORT_AGENT",
    "CANONICAL_AGENTS",
]
