import os
import httpx
from fastapi import Depends, Header
from app.db import Error, local, require, transaction
from app.services.events import Event


def identity(authorization: str = Header("")):
    require(authorization.startswith("Bearer "), "Sign in required", 401)
    token = authorization[7:]
    if local():
        require(token in ("admin", "judge", "student", "partner", "rival"), "Invalid demo user", 401)
        with transaction() as db:
            user = db.need("select * from profiles where id=?", token)
    else:
        url = os.environ["SUPABASE_URL"]
        require(url.startswith("https://"), "Authentication configuration error", 503)
        try:
            response = httpx.get(url.rstrip("/") + "/auth/v1/user", timeout=6,
                                 headers={"Authorization": authorization, "apikey": os.environ["SUPABASE_PUBLISHABLE_KEY"]})
        except httpx.HTTPError:
            raise Error("Authentication unavailable", 503)
        require(response.status_code == 200, "Session expired", 401)
        record = response.json()
        require(record.get("email") and record.get("email_confirmed_at"), "Verify your email")
        with transaction() as db:
            user = db.get("select * from profiles where id=?", record["id"])
            if not user or user["email"] != record["email"]:
                user = db.need("""insert into profiles(id,email) values (?,?)
                      on conflict(id) do update set email=excluded.email returning *""", record["id"], record["email"])
    require(not user["disabled"])
    return user


def event(cid: str, user=Depends(identity)):
    with transaction() as db:
        yield Event(db, user, cid)
