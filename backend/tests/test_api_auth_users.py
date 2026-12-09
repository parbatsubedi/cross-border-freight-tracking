"""Auth (login, OAuth2 form, tokens, profile) and user management permissions."""

import uuid

from jose import jwt

from app.core.config import settings
from app.core.security import create_access_token
from tests.support import PASSWORD, token


def _new_phone() -> str:
    return f"+97798{uuid.uuid4().int % 10**8:08d}"


# ---------------------------------------------------------------- auth

async def test_login_returns_token_and_profile(client, world):
    owner = world["owner"]
    r = await client.post("/auth/login", json={"phone_number": owner.phone_number, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"].lower() == "bearer" and body["expires_in"] > 0
    assert body["user"]["user_id"] == str(owner.user_id) and body["user"]["role"] == "SME_OWNER"
    assert "password_hash" not in body["user"]


async def test_login_normalises_phone_format(client, world):
    # "+977 98-xxxx" with spaces/dashes is the same number.
    p = world["owner"].phone_number
    spaced = f"{p[:4]} {p[4:6]}-{p[6:]}"
    r = await client.post("/auth/login", json={"phone_number": spaced, "password": PASSWORD})
    assert r.status_code == 200


async def test_login_unknown_user_and_invalid_phone(client):
    r = await client.post("/auth/login", json={"phone_number": "+9779899999999", "password": PASSWORD})
    assert r.status_code == 401
    r = await client.post("/auth/login", json={"phone_number": "not-a-phone", "password": PASSWORD})
    assert r.status_code == 422


async def test_oauth2_form_login(client, world):
    r = await client.post("/auth/token", data={"username": world["admin"].phone_number, "password": PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "ADMIN"
    r = await client.post("/auth/token", data={"username": world["admin"].phone_number, "password": "wrong-password"})
    assert r.status_code == 401
    r = await client.post("/auth/token", data={"username": "garbage", "password": PASSWORD})
    assert r.status_code == 401


async def test_me_requires_valid_token(client, world):
    assert (await client.get("/auth/me")).status_code == 401
    assert (await client.get("/auth/me", headers={"Authorization": "Bearer not.a.jwt"})).status_code == 401

    # Signed with the wrong key.
    forged = jwt.encode({"sub": str(world["admin"].user_id), "role": "ADMIN"}, "wrong-secret", algorithm=settings.JWT_ALGORITHM)
    assert (await client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"})).status_code == 401

    # Valid signature, but the user does not exist.
    ghost, _ = create_access_token(uuid.uuid4(), "ADMIN")
    assert (await client.get("/auth/me", headers={"Authorization": f"Bearer {ghost}"})).status_code == 401


async def test_expired_token_rejected(client, world, monkeypatch):
    monkeypatch.setattr(settings, "ACCESS_TOKEN_EXPIRE_MINUTES", -1)
    expired, _ = create_access_token(world["owner"].user_id, "SME_OWNER")
    monkeypatch.undo()
    assert (await client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})).status_code == 401


async def test_me_profile_update_language_and_password(client, world):
    h = await token(client, world["driver"])
    r = await client.get("/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["phone_number"] == world["driver"].phone_number

    r = await client.patch("/auth/me", headers=h, json={"preferred_lang": "ne", "full_name": "Ram Bahadur"})
    assert r.status_code == 200 and r.json()["preferred_lang"] == "ne" and r.json()["full_name"] == "Ram Bahadur"
    assert (await client.patch("/auth/me", headers=h, json={"preferred_lang": "fr"})).status_code == 422
    assert (await client.patch("/auth/me", headers=h, json={"password": "short"})).status_code == 422

    r = await client.patch("/auth/me", headers=h, json={"password": "NewPass@2026"})
    assert r.status_code == 200
    phone = world["driver"].phone_number
    assert (await client.post("/auth/login", json={"phone_number": phone, "password": PASSWORD})).status_code == 401
    assert (await client.post("/auth/login", json={"phone_number": phone, "password": "NewPass@2026"})).status_code == 200


async def test_role_cannot_be_self_escalated(client, world):
    h = await token(client, world["driver"])
    r = await client.patch("/auth/me", headers=h, json={"role": "ADMIN"})
    # Unknown fields are ignored; the role never changes.
    assert r.status_code == 200 and r.json()["role"] == "DRIVER"


# ---------------------------------------------------------------- users

async def test_user_listing_scope(client, world):
    admin_h = await token(client, world["admin"])
    owner_h = await token(client, world["owner"])

    r = await client.get("/users", headers=admin_h, params={"limit": 200})
    ids = {u["user_id"] for u in r.json()["items"]}
    assert {str(world["owner"].user_id), str(world["outsider"].user_id)} <= ids

    r = await client.get("/users", headers=owner_h)
    assert r.status_code == 200
    assert {u["company_id"] for u in r.json()["items"]} == {str(world["owner"].company_id)}

    r = await client.get("/users", headers=admin_h, params={"role": "AGENT", "limit": 200})
    assert r.json()["items"] and {u["role"] for u in r.json()["items"]} == {"AGENT"}

    for who in ("driver", "agent"):
        assert (await client.get("/users", headers=await token(client, world[who]))).status_code == 403


async def test_user_pagination(client, world):
    admin_h = await token(client, world["admin"])
    first = (await client.get("/users", headers=admin_h, params={"limit": 2, "offset": 0})).json()
    second = (await client.get("/users", headers=admin_h, params={"limit": 2, "offset": 2})).json()
    assert first["limit"] == 2 and len(first["items"]) == 2 and first["total"] >= 5
    assert not {u["user_id"] for u in first["items"]} & {u["user_id"] for u in second["items"]}
    assert (await client.get("/users", headers=admin_h, params={"limit": 0})).status_code == 422


async def test_owner_creates_users_only_in_own_company(client, world):
    owner_h = await token(client, world["owner"])
    base = {"full_name": "New Driver", "password": "Driver@2026", "role": "DRIVER", "preferred_lang": "ne"}

    r = await client.post("/users", headers=owner_h, json={**base, "phone_number": _new_phone(),
                                                           "company_id": str(world["owner"].company_id)})
    assert r.status_code == 201 and r.json()["company_id"] == str(world["owner"].company_id)
    assert "password" not in r.json() and "password_hash" not in r.json()

    r = await client.post("/users", headers=owner_h, json={**base, "phone_number": _new_phone(),
                                                           "company_id": str(world["outsider"].company_id)})
    assert r.status_code == 403
    r = await client.post("/users", headers=owner_h, json={**base, "role": "ADMIN", "phone_number": _new_phone(),
                                                           "company_id": str(world["owner"].company_id)})
    assert r.status_code == 403


async def test_admin_creates_user_and_duplicates_conflict(client, world):
    admin_h = await token(client, world["admin"])
    body = {"full_name": "Ops Admin", "phone_number": _new_phone(), "password": "Admin@2026", "role": "ADMIN"}
    r = await client.post("/users", headers=admin_h, json=body)
    assert r.status_code == 201 and r.json()["preferred_lang"] == "en"
    assert (await client.post("/users", headers=admin_h, json=body)).status_code == 409
    # The new user can log in.
    r = await client.post("/auth/login", json={"phone_number": body["phone_number"], "password": "Admin@2026"})
    assert r.status_code == 200


async def test_user_create_validation(client, world):
    admin_h = await token(client, world["admin"])
    ok = {"full_name": "Valid Name", "phone_number": _new_phone(), "password": "Valid@2026", "role": "DRIVER"}
    for bad in ({"password": "short"}, {"full_name": "X"}, {"role": "CAPTAIN"}, {"phone_number": "12"},
                {"preferred_lang": "de"}):
        assert (await client.post("/users", headers=admin_h, json={**ok, **bad})).status_code == 422, bad


async def test_get_and_update_user_respects_scope(client, world):
    owner_h = await token(client, world["owner"])
    admin_h = await token(client, world["admin"])
    driver_id = world["driver"].user_id  # driver has no company
    own_id = world["owner"].user_id

    assert (await client.get(f"/users/{own_id}", headers=owner_h)).status_code == 200
    assert (await client.get(f"/users/{world['outsider'].user_id}", headers=owner_h)).status_code == 404
    assert (await client.get(f"/users/{driver_id}", headers=owner_h)).status_code == 404
    assert (await client.get(f"/users/{uuid.uuid4()}", headers=admin_h)).status_code == 404

    r = await client.patch(f"/users/{driver_id}", headers=admin_h, json={"full_name": "Renamed", "password": "Reset@2026"})
    assert r.status_code == 200 and r.json()["full_name"] == "Renamed"
    phone = world["driver"].phone_number
    assert (await client.post("/auth/login", json={"phone_number": phone, "password": "Reset@2026"})).status_code == 200
    assert (await client.patch(f"/users/{world['outsider'].user_id}", headers=owner_h, json={"full_name": "Hacked"})).status_code == 404
    assert (await client.patch(f"/users/{uuid.uuid4()}", headers=admin_h, json={"full_name": "Nobody"})).status_code == 404
