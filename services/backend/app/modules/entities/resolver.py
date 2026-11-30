"""Resolve spoken names to stored records; model suggestions never become IDs by themselves."""

import unicodedata
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join("".join(char if char.isalnum() or unicodedata.category(char).startswith("M")
                            else " " for char in normalized).split())


class ResolutionError(ValueError):
    def __init__(self, kind: str, spoken: str, candidates: list[str] | None = None):
        self.kind = kind
        self.spoken = spoken
        self.candidates = candidates or []
        if kind == "ambiguous":
            super().__init__(f"'{spoken}' is ambiguous: {', '.join(self.candidates[:5])}. Which one did you mean?")
        else:
            super().__init__(f"'{spoken}' was not found in this shop. Check the name or create a new record.")


def _names(row) -> list[str]:
    return [row.name, *(getattr(row, "aliases", None) or [])]


def rank_rows(rows: list, spoken: str, variants: list[str] | None = None) -> list[tuple[float, object]]:
    """Prefer exact spoken/verified aliases, then GPT search candidates, then conservative fuzzy matches."""
    original = normalize_name(spoken)
    alternatives = list(dict.fromkeys(normalize_name(value) for value in (variants or [])
                                      if value.strip() and
                                      (len(original.split()) <= 1 or
                                       len(normalize_name(value).split()) >= len(original.split()))))[:8]
    scores = []
    for row in rows:
        keys = [normalize_name(value) for value in _names(row)]
        if original in keys:
            score = 1.0
        elif any(value in keys for value in alternatives):
            score = 0.96
        else:
            score = max((SequenceMatcher(None, candidate, key).ratio()
                         for candidate in [original, *alternatives] for key in keys), default=0.0)
            if original and any(original in key.split() for key in keys):
                score = max(score, 0.88)
        if score >= 0.84:
            scores.append((score, row))
    return sorted(scores, key=lambda pair: (-pair[0], pair[1].name))


async def resolve_row(session: AsyncSession, model, shop_id: UUID, spoken: str,
                      variants: list[str] | None = None, *, allow_missing: bool = False):
    if not spoken or not normalize_name(spoken):
        raise ValueError("Please provide a name.")
    rows = list((await session.scalars(select(model).where(model.shop_id == shop_id))).all())
    ranked = rank_rows(rows, spoken, variants)
    if not ranked:
        if allow_missing:
            return None
        raise ResolutionError("missing", spoken)
    top_score, top = ranked[0]
    if len(ranked) > 1 and top_score - ranked[1][0] < 0.07:
        raise ResolutionError("ambiguous", spoken, [row.name for _, row in ranked[:5]])
    if top_score < 0.9:
        raise ResolutionError("ambiguous", spoken, [row.name for _, row in ranked[:5]])
    return top


async def assert_unique_name(session: AsyncSession, model, shop_id: UUID, name: str,
                             aliases: list[str], exclude_id: UUID | None = None) -> None:
    # Serialize name/alias changes within a shop, including concurrent voice and form requests.
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(shop_id)))))
    proposed = [normalize_name(value) for value in [name, *aliases]]
    if any(not value for value in proposed) or len(proposed) != len(set(proposed)):
        raise ValueError("Name and aliases must be distinct")
    rows = (await session.scalars(select(model).where(model.shop_id == shop_id))).all()
    for row in rows:
        if row.id != exclude_id and set(proposed).intersection(normalize_name(value) for value in _names(row)):
            raise ValueError(f"Name or alias already belongs to {row.name}")
