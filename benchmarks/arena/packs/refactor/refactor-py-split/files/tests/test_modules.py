import io
import os
import tempfile
import unittest

from opskit import batch, config, deploy, naming, report
from opskit.cli import main


class ModulesTest(unittest.TestCase):
    def test_naming(self):
        self.assertEqual(naming.env_var("Billing API"), "BILLING_API")
        self.assertEqual(naming.distinct_slugs(["A b", "a-b", "C"]), ["a-b", "c"])

    def test_config(self):
        got = config.load_settings({"db": {"connect_timeout": "5s", "port": 1}}, {"db": {"port": 2}})
        self.assertEqual(got, {"db": {"connect_timeout": 5, "port": 2}})

    def test_report(self):
        runs = [{"name": "a", "status": "ok", "seconds": 61}, {"name": "b", "status": "ok", "seconds": 1}]
        self.assertEqual(report.summarize_runs(runs), ["ok: 2 runs in 1m 2s", "total: 2 runs"])

    def test_batch(self):
        self.assertEqual(batch.plan_batches([["a", "b"], ["b", ["c"]]], 2), [["a", "b"], ["c"]])

    def test_deploy(self):
        with tempfile.TemporaryDirectory() as d:
            res = deploy.deploy(d, "My Svc", "v1", {"bin/app": "x"})
            self.assertEqual(res["written"], 1)
            self.assertTrue(os.path.exists(os.path.join(d, "my-svc", "v1", "bin", "app")))
            self.assertEqual(deploy.describe(d, res["dir"]), os.path.join("my-svc", "v1"))

    def test_cli(self):
        out = io.StringIO()
        main(["task", "slug", "Hello World"], out)
        main(["task", "human", "61"], out)
        self.assertEqual(out.getvalue(), "hello-world\n1m 1s\n")


if __name__ == "__main__":
    unittest.main()
