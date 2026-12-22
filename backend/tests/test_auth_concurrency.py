"""A blocked synchronous auth lookup must not block the ASGI event loop."""

import asyncio
import threading
from unittest.mock import Mock

from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.core.security import require_private_access, session_cookie_name
from app.db.session import get_db
from app.models import AuthUser
from app.services.auth_service import AuthService


def test_waiting_database_auth_leaves_other_requests_responsive(monkeypatch):
    settings = Settings(_env_file=None, app_env="test", auth_enabled=True, auth_cookie_secure=False)
    user = AuthUser(id=123456, username="concurrency-fixture", role="admin", status="active")
    db = Mock()
    entered, release = threading.Event(), threading.Event()

    def resolve_session(_self, _db, token):
        if token != "synthetic-session":
            return None
        entered.set()
        assert release.wait(timeout=6), "fixture auth wait was never released"
        return user

    monkeypatch.setattr(AuthService, "resolve_session", resolve_session)
    probe = FastAPI()
    probe.dependency_overrides[get_settings] = lambda: settings
    probe.dependency_overrides[get_db] = lambda: db

    @probe.get("/private-probe", dependencies=[Depends(require_private_access)])
    def private_probe():
        return {"private": True}

    @probe.get("/alive")
    async def alive():
        return {"alive": True}

    async def exercise():
        # The fallback releases a broken implementation without hanging pytest.
        # Passing requires the heartbeat to finish BEFORE this release, not just
        # to eventually complete after a blocked event loop resumes.
        fallback = threading.Timer(3, release.set)
        fallback.start()
        try:
            async with AsyncClient(transport=ASGITransport(app=probe), base_url="http://fixture") as client:
                private = asyncio.create_task(client.get("/private-probe", headers={
                    "Cookie": f"{session_cookie_name(settings)}=synthetic-session",
                }))
                async def wait_for_auth():
                    while not entered.is_set():
                        if private.done():
                            result = await private
                            raise AssertionError(f"private request skipped auth: {result.status_code}")
                        await asyncio.sleep(0.001)
                try:
                    await asyncio.wait_for(wait_for_auth(), timeout=5)
                    heartbeat = await client.get("/alive")
                    answered_while_auth_waited = not release.is_set()
                finally:
                    release.set()
                response = await private
                assert heartbeat.status_code == response.status_code == 200
                assert heartbeat.json() == {"alive": True}
                assert response.json() == {"private": True}
                assert answered_while_auth_waited, "database auth blocked the ASGI event loop"
                denied = await client.get("/private-probe")
                assert denied.status_code == 401
        finally:
            release.set()
            fallback.cancel()
            fallback.join()

    asyncio.run(exercise())
    db.expunge.assert_called_once_with(user)
    db.rollback.assert_called_once_with()
