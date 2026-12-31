from __future__ import annotations

from fastapi import HTTPException, Request

from ..context import AppContext


def get_ctx(request: Request) -> AppContext:
    """Die Kasse, für die diese Anfrage gilt (in api.py geprüft und gesetzt)."""
    return request.state.kasse


def get_db(request: Request):
    with request.state.kasse.session_factory() as s:
        yield s


def betreiber_noetig(request: Request) -> None:
    if not request.state.person.betreiber:
        raise HTTPException(403, "Das kann nur, wer BankPocket betreibt.")
