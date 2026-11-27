"""Small helpers shared by the route modules."""
from __future__ import annotations

from fastapi import HTTPException


def or_404(obj, label: str = "Resource"):
    """Return `obj`, or raise the 404 every route uses for a missing row."""
    if not obj:
        raise HTTPException(status_code=404, detail=f"{label} not found.")
    return obj
