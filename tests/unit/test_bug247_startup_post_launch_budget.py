"""BUG-247 regression tests: post-launch connection deadline budget in creo_startup."""

import unittest

from creo_mechdog import creo_startup
from tests import test_creo_startup as startup_tests

SESSION_NOT_FOUND = {
    "connected": False,
    "connection_state": "not_found_or_unreadable",
    "toolkit_code": -4,
    "worker_exit_code": 20,
}
PROBE_TIMEOUT = {
    "connected": False,
    "connection_state": "probe_timeout",
    "toolkit_code": None,
    "message": "probe helper timed out",
}


class Bug247PostLaunchBudgetTests(unittest.TestCase):
    def setUp(self):
        self.fixture = startup_tests.CreoStartupTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.startup = self.fixture.startup
        self.clock = self.fixture.clock

    def drive(
        self, *, retry: bool = False, deadline: float = 300.0, force_new_session: bool = False
    ):
        self.startup._phase_deadline = None
        self.startup._expired = False
        settings = creo_startup.Settings.load()
        self.startup._attempt_deadline = deadline
        self.startup._drive(settings, retry, deadline, force_new_session=force_new_session)
        return self.startup.status()

    def test_mid_loop_launch_extends_deadline_for_new_creo(self):
        """When probing an exiting Creo burns 118s of a 120s timeout, launching a
        fresh Creo must receive a post-launch connection window (capped by total_deadline)
        instead of expiring 2s later."""
        self.fixture.config["creo_startup_timeout_seconds"] = 120
        self.fixture.config["startup_total_budget_seconds"] = 300
        self.fixture.config["creo_probe_timeout_seconds"] = 15

        # 1) Initial inventory: old Creo exists.
        # 2) Loop iter 1 pre-probe: old Creo exists -> probe burns 118s and returns -4.
        # 3) Loop iter 1 post-probe: old Creo vanished -> launch_creo runs at t=118.
        # 4) Loop iter 2 pre-probe: new Creo exists -> probe runs at t=118.5 with
        #    extended deadline (238.0), boots for 15s (to t=133.5), and connects!
        self.fixture.inventory.side_effect = [
            self.fixture.existing(),
            self.fixture.existing(),
            {"processes": [], "uncertain": False},
            self.fixture.existing(),
            self.fixture.existing(),
        ]
        seen_deadlines: list[float] = []

        def fake_probe(*, connect_timeout_seconds, build_worker, deadline):
            seen_deadlines.append(deadline)
            if len(seen_deadlines) == 1:
                self.clock.elapsed += 118.0
                return dict(SESSION_NOT_FOUND)
            # Simulate new Creo booting 15 seconds (past the old 120s deadline).
            self.clock.elapsed += 15.0
            return {
                "connected": True,
                "connection_state": "connected",
                "toolkit_code": 0,
            }

        self.fixture.probe.side_effect = fake_probe

        status = self.drive(retry=True, deadline=300.0)

        self.assertEqual(status["state"], "ready")
        self.assertTrue(status["connected"])
        self.assertEqual(self.fixture.launch.call_count, 1)
        self.assertEqual(len(seen_deadlines), 2)
        self.assertAlmostEqual(seen_deadlines[0], 120.0, places=3)
        self.assertGreaterEqual(seen_deadlines[1], 238.0)
        self.assertLessEqual(seen_deadlines[1], 300.0)

    def test_force_new_session_after_probe_timeout_extends_deadline(self):
        """Explicit force_new_session=true after a near-deadline probe_timeout must
        also extend the connection deadline for the newly launched Creo."""
        self.fixture.config["creo_startup_timeout_seconds"] = 120
        self.fixture.config["startup_total_budget_seconds"] = 300
        self.fixture.config["creo_probe_timeout_seconds"] = 15

        self.fixture.inventory.return_value = self.fixture.existing()
        seen_deadlines: list[float] = []

        def fake_probe(*, connect_timeout_seconds, build_worker, deadline):
            seen_deadlines.append(deadline)
            if len(seen_deadlines) == 1:
                self.clock.elapsed += 118.5
                return dict(PROBE_TIMEOUT)
            self.clock.elapsed += 12.0
            return {
                "connected": True,
                "connection_state": "connected",
                "toolkit_code": 0,
            }

        self.fixture.probe.side_effect = fake_probe

        status = self.drive(retry=True, deadline=300.0, force_new_session=True)

        self.assertEqual(status["state"], "ready")
        self.assertTrue(status["connected"])
        self.assertEqual(self.fixture.launch.call_count, 1)
        self.assertEqual(len(seen_deadlines), 2)
        self.assertAlmostEqual(seen_deadlines[0], 120.0, places=3)
        self.assertGreaterEqual(seen_deadlines[1], 238.5)
        self.assertLessEqual(seen_deadlines[1], 300.0)

    def test_post_launch_extension_never_exceeds_total_deadline(self):
        """Post-launch deadline extension must always remain capped by total_deadline."""
        self.fixture.config["creo_startup_timeout_seconds"] = 120
        self.fixture.config["startup_total_budget_seconds"] = 150
        self.fixture.config["creo_probe_timeout_seconds"] = 15

        self.fixture.inventory.side_effect = [
            self.fixture.existing(),
            self.fixture.existing(),
            {"processes": [], "uncertain": False},
            self.fixture.existing(),
            self.fixture.existing(),
        ]
        seen_deadlines: list[float] = []

        def fake_probe(*, connect_timeout_seconds, build_worker, deadline):
            seen_deadlines.append(deadline)
            if len(seen_deadlines) == 1:
                self.clock.elapsed += 118.0
                return dict(SESSION_NOT_FOUND)
            self.clock.elapsed += 10.0
            return {
                "connected": True,
                "connection_state": "connected",
                "toolkit_code": 0,
            }

        self.fixture.probe.side_effect = fake_probe

        status = self.drive(retry=True, deadline=150.0)

        self.assertEqual(status["state"], "ready")
        self.assertEqual(len(seen_deadlines), 2)
        self.assertAlmostEqual(seen_deadlines[1], 150.0, places=3)


if __name__ == "__main__":
    unittest.main()
