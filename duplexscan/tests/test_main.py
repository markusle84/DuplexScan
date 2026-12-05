from __future__ import annotations

import asyncio
from pathlib import Path

import httpx

from app.config import Paths, Settings
from app.jobs import JobManager
from app.main import app
from app.storage import JobStore


def make_client(tmp_path: Path) -> tuple[httpx.AsyncClient, JobStore]:
    paths = Paths(data=tmp_path / "data", share=tmp_path / "share")
    paths.ensure()
    settings = Settings(output_dir=str(paths.share / "scans"))
    store = JobStore(paths.jobs)
    manager = JobManager(paths, store, settings)
    app.state.paths = paths
    app.state.settings = settings
    app.state.store = store
    app.state.manager = manager
    app.state.ftp = type("Ftp", (), {"running": False})()
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test"), store


def test_delete_route_removes_job(tmp_path: Path) -> None:
    async def scenario() -> None:
        client, store = make_client(tmp_path)
        async with client:
            job = store.create(None, None, {})
            response = await client.post(f"/jobs/{job.id}/delete", follow_redirects=False)
            assert response.status_code == 303
            assert response.headers["location"] == "/?deleted=1"
            assert store.list() == []

    asyncio.run(scenario())


def test_delete_route_unknown_job(tmp_path: Path) -> None:
    async def scenario() -> None:
        client, _ = make_client(tmp_path)
        async with client:
            response = await client.post("/jobs/doesnotexist/delete", follow_redirects=False)
            assert response.status_code == 404

    asyncio.run(scenario())
