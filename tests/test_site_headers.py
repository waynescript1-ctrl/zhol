"""Ответы сайта (/, /sw.js, /web/*): gzip и заголовки безопасности (app/demo.py, SiteMiddleware).
Ответы API — /tutor, /health, /demo/*, /courses/* — этот слой не трогает: ни сжатия, ни заголовков,
тело /tutor байт в байт то же, что без слоя."""
from __future__ import annotations

import gzip

import pytest
from fastapi.testclient import TestClient

from _data import CHECK
from app.demo import WEB_DIR, SITE_HEADERS, is_site_path

SITE = ["/", "/sw.js", "/web/index.html", "/web/teacher.html", "/web/practice.html", "/web/app.js",
        "/web/style.css", "/web/glow.js", "/web/teacher.demo.csv"]


@pytest.fixture(scope="module")
def client():
    from app.server import app
    with TestClient(app) as c:
        yield c


def _security(headers) -> dict:
    return {k: headers.get(k) for k, _ in SITE_HEADERS}


@pytest.mark.parametrize("path", SITE)
def test_site_responses_are_gzipped_with_headers(client, path):
    r = client.get(path, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in r.headers.get("vary", "").lower()
    assert _security(r.headers) == dict(SITE_HEADERS)
    name = "index.html" if path == "/" else path.rsplit("/", 1)[1]
    assert r.content == (WEB_DIR / name).read_bytes()  # клиент распаковал: тот же файл


def test_header_values():
    assert dict(SITE_HEADERS) == {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                                  "Content-Security-Policy": "frame-ancestors 'self'"}


def test_without_gzip_support_plain_body(client):
    r = client.get("/web/app.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r.headers
    assert r.content == (WEB_DIR / "app.js").read_bytes()
    assert _security(r.headers) == dict(SITE_HEADERS)


def test_service_worker_headers_kept(client):
    r = client.get("/sw.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers["service-worker-allowed"] == "/"
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["content-type"].startswith("text/javascript")


def test_png_not_recompressed(client):
    r = client.get("/web/icons/icon-192.png", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers
    assert _security(r.headers) == dict(SITE_HEADERS)


def test_range_request_not_gzipped(client):
    r = client.get("/web/app.js", headers={"Accept-Encoding": "gzip", "Range": "bytes=0-99"})
    assert r.status_code == 206 and "content-encoding" not in r.headers
    assert r.content == (WEB_DIR / "app.js").read_bytes()[:100]


def test_raw_gzip_bytes_decode(client):
    # то же, что получит браузер «по сети»: сжатые байты распаковываются в файл
    with client.stream("GET", "/web/style.css", headers={"Accept-Encoding": "gzip"}) as r:
        raw = b"".join(r.iter_raw())
    assert gzip.decompress(raw) == (WEB_DIR / "style.css").read_bytes()
    assert len(raw) < (WEB_DIR / "style.css").stat().st_size / 2


@pytest.mark.parametrize("path", ["/tutor", "/health", "/demo/samples", "/courses", "/demo/info"])
def test_api_paths_untouched(path):
    assert not is_site_path(path)


def _tutor_payload():
    row = CHECK[0]
    return {k: row[k] for k in ("id", "subject", "language", "task", "correct_answer", "student_answer")}


def test_tutor_response_unchanged(client):
    for enc in ("gzip", "identity"):
        r = client.post("/tutor", json=_tutor_payload(), headers={"Accept-Encoding": enc})
        assert r.status_code == 200
        assert "content-encoding" not in r.headers
        assert all(k not in r.headers for k, _ in SITE_HEADERS)
    a = client.post("/tutor", json=_tutor_payload(), headers={"Accept-Encoding": "gzip"})
    b = client.post("/tutor", json=_tutor_payload(), headers={"Accept-Encoding": "identity"})
    assert a.content == b.content


def test_middleware_passes_api_messages_as_is():
    """Для не-сайта слой отдаёт ровно те же сообщения ASGI (заголовки и байты тела), что и приложение."""
    import asyncio

    from app.demo import SiteMiddleware

    body = b'{"diagnosis":"x","hint_steps":["a","b"],"check_question":"?"}' * 40
    start = {"type": "http.response.start", "status": 200,
             "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]}

    async def inner(scope, receive, send):
        await send(dict(start))
        await send({"type": "http.response.body", "body": body})

    async def run(path):
        got = []

        async def send(m):
            got.append(m)

        async def receive():
            return {"type": "http.request", "body": b""}

        scope = {"type": "http", "method": "POST", "path": path, "headers": [(b"accept-encoding", b"gzip")]}
        await SiteMiddleware(inner)(scope, receive, send)
        return got

    for path in ("/tutor", "/demo/tutor", "/courses/x/report", "/class/check"):
        got = asyncio.run(run(path))
        assert got == [start, {"type": "http.response.body", "body": body}], path
    site = asyncio.run(run("/web/x.js"))
    assert (b"content-encoding", b"gzip") in site[0]["headers"]


def test_api_json_not_gzipped(client):
    for path in ("/demo/samples", "/courses", "/health"):
        r = client.get(path, headers={"Accept-Encoding": "gzip"})
        assert r.status_code == 200 and "content-encoding" not in r.headers, path
        assert "content-security-policy" not in r.headers, path
