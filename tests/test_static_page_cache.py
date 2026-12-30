"""The served page must be sent anew so a new frontend build is picked up on the next launch."""
import unittest

from fastapi.testclient import TestClient

from backend.orchestrator_server import select_shared_app
from backend.product_app import _SpaStaticFiles, frontend_dist

app, _ = select_shared_app("auto")  # the app the server serves


class StaticPageCacheTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app, base_url="http://127.0.0.1:8000")

    def test_page_is_sent_whole_on_every_load(self) -> None:
        first = self.client.get("/")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.headers.get("cache-control"), "no-cache")
        again = self.client.get("/", headers={"If-None-Match": first.headers["etag"], "If-Modified-Since": first.headers["last-modified"]})
        self.assertEqual((again.status_code, again.text), (200, first.text))
        self.assertEqual(again.headers.get("cache-control"), "no-cache")

    def test_a_new_build_with_the_same_date_and_size_is_shown(self) -> None:
        """26 Dec 2026: after an update the window kept the old version, because both pages had the same date and size."""
        import os
        import tempfile

        from fastapi import FastAPI

        with tempfile.TemporaryDirectory() as d:
            page = os.path.join(d, "index.html")

            def build(name: str) -> None:
                with open(page, "w", encoding="utf-8") as f:
                    f.write(f"<script src=/assets/{name}.js></script>")
                os.utime(page, (1_700_000_000, 1_700_000_000))

            build("old1")
            site = FastAPI()
            site.mount("/", _SpaStaticFiles(directory=d, html=True))
            client = TestClient(site)
            old = client.get("/")
            build("new2")
            new = client.get("/", headers={"If-None-Match": old.headers["etag"], "If-Modified-Since": old.headers["last-modified"]})
            self.assertEqual(new.status_code, 200)
            self.assertIn("new2", new.text)

    def test_hashed_assets_keep_default_caching(self) -> None:
        import os

        name = next(n for n in os.listdir(os.path.join(frontend_dist, "assets")) if n.endswith(".js"))
        response = self.client.get(f"/assets/{name}")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.headers.get("cache-control"))


if __name__ == "__main__":
    unittest.main()
