# -*- coding: utf-8 -*-
from __future__ import annotations

import os

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from http_core import boot, handle

PORT = int(os.environ.get("WALREPRO_PORT") or "15200")


async def all_routes(request: Request):
    path = request.url.path
    if request.url.query:
        path = path + "?" + request.url.query
    body = None
    if request.method == "POST":
        try:
            body = await request.json()
        except Exception:
            body = {}
    status, payload, content_type, set_cookie, delete_cookie, redirect = handle(
        request.method,
        path,
        body,
        dict(request.cookies),
        {key: value for key, value in request.headers.items()},
    )
    if redirect:
        return RedirectResponse(redirect, status_code=302)
    response = Response(payload, status_code=status, media_type=content_type)
    if set_cookie:
        response.set_cookie(set_cookie[0], set_cookie[1], httponly=True, path="/", max_age=12 * 3600)
    if delete_cookie:
        response.delete_cookie(delete_cookie, path="/")
    return response


def create_app() -> Starlette:
    boot()
    return Starlette(
        routes=[
            Route("/{path:path}", all_routes, methods=["GET", "POST"]),
            Route("/", all_routes, methods=["GET", "POST"]),
        ]
    )


def main() -> None:
    uvicorn.run(create_app(), host="0.0.0.0", port=PORT, log_level="info")


if __name__ == "__main__":
    main()
