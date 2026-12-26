"""Runs the mock Google as a small web server: PYTHONPATH=backend uv run python -m mock_google"""

import os

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from mock_google.demo import demo_world
from mock_google.world import MockGoogle


def app(google: MockGoogle) -> Starlette:
    async def answer(request: Request) -> Response:
        body = await request.body()
        asked = httpx.Request(request.method, str(request.url), headers=request.headers.raw, content=body)
        try:
            given = google.handle(asked)
        except httpx.ReadTimeout:  # a lost answer
            return Response(status_code=504)
        kept = {
            key: value for key, value in given.headers.items() if key in ("content-type", "location", "retry-after")
        }
        return Response(given.content, given.status_code, kept)

    return Starlette(routes=[Route("/{path:path}", answer, methods=["GET", "POST", "PUT"])])


if __name__ == "__main__":
    uvicorn.run(app(demo_world()), host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8200")))
