"""გამოწერის API მყიდველისთვის: ინფორმაცია, გამოწერა (ბარათით), გაუქმება, აღდგენა."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request

from .deps import current_user, get_db, require_user
from .membership import (SubscriptionError, cancel_subscription, get_store_settings, get_subscription,
                         refresh_pending_subscription, resume_subscription, serialize_subscription,
                         start_subscription)

router = APIRouter(prefix="/api/subscription", tags=["subscription"])


def _state(db: sqlite3.Connection, user) -> dict:
    store = get_store_settings(db)
    subscription = get_subscription(db, user["id"]) if user else None
    return {
        "subscription": serialize_subscription(db, subscription, store),
        "delivery": {"fee_minor": store["delivery_fee_minor"],
                     "free_from_minor": store["free_delivery_from_minor"],
                     "days": store["delivery_days"]},
    }


@router.get("")
def subscription_info(request: Request, user=Depends(current_user), db: sqlite3.Connection = Depends(get_db)):
    """სტუმარსაც უბრუნდება გეგმის ფასი და მიტანის პირობები."""
    if user:
        refresh_pending_subscription(db, request.app.state.payment_provider, user["id"])
    return _state(db, user)


@router.post("")
def subscribe(request: Request, user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    state = request.app.state
    try:
        url = start_subscription(db, state.payment_provider, user, get_store_settings(db), state.settings.public_url)
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return {"payment_url": url}


@router.post("/cancel")
def cancel(user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    try:
        cancel_subscription(db, user["id"])
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return _state(db, user)


@router.post("/resume")
def resume(user=Depends(require_user), db: sqlite3.Connection = Depends(get_db)):
    try:
        resume_subscription(db, user["id"])
    except SubscriptionError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return _state(db, user)
