"""A test client over a small synthetic data set or an empty workspace."""

import tempfile
import unittest
from pathlib import Path

from procurement import generate, workspace
from procurement.web.app import create_app


class WebTestCase(unittest.TestCase):
    """Starts without data."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db = self.folder / "web.db"
        app = create_app(self.db)
        app.testing = True  # an error in a page fails the test with its traceback
        self.client = app.test_client()

    def page(self, url, status=200):
        response = self.client.get(url)
        self.assertEqual(response.status_code, status, f"{url}: {response.text[:2000]}")
        return response.text


class SampleTestCase(WebTestCase):
    """Starts with 1,200 generated PO lines, built once for all tests of a class."""

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        data, path = Path(folder.name) / "data", Path(folder.name) / "sample.db"
        generate.write_sample(data, 1200, 40, 5)
        workspace.build(path, data)
        cls.sample = path.read_bytes()

    def setUp(self):
        super().setUp()
        self.db.write_bytes(self.sample)
