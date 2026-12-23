import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import tempfile
import unittest

import monitor as m

with open(os.path.join(os.path.dirname(__file__), "../sites/video2mp4.com.json")) as spec_file:
    SPEC = json.load(spec_file)["monitor"]
NOW = dt.datetime(2026, 12, 24, 1, 0, tzinfo=dt.timezone.utc)


def counts(**kw):
    return {name: {"events": n, "visitors": n} for name, n in kw.items()}


class Rates(unittest.TestCase):
    def alerts(self, **kw):
        return [key for key, _ in m.rate_alerts(counts(**kw), SPEC)]

    def test_alerts_only_above_threshold(self):
        self.assertEqual(self.alerts(resolve_ok=65, resolve_fail=35), [])
        self.assertEqual(self.alerts(resolve_ok=60, resolve_fail=40), ["rate:resolve"])
        self.assertEqual(self.alerts(download_start=100, download_fail=21), ["rate:download"])

    def test_small_samples_stay_quiet(self):
        self.assertEqual(self.alerts(resolve_ok=0, resolve_fail=19), [])
        self.assertEqual(self.alerts(resolve_ok=0, resolve_fail=20), ["rate:resolve"])

    def test_invalid_links_never_alert_hourly(self):
        self.assertEqual(self.alerts(url_submit=1, url_invalid=500), [])


class Cooldown(unittest.TestCase):
    def test_same_problem_once_in_six_hours(self):
        alerts = [("silent", "x"), ("backup", "y")]
        state = {"silent": (NOW - dt.timedelta(hours=5)).isoformat()}
        self.assertEqual(m.due(alerts, state, NOW), [("backup", "y")])
        state = {"silent": (NOW - dt.timedelta(hours=6)).isoformat()}
        self.assertEqual(m.due(alerts, state, NOW), alerts)


class Backup(unittest.TestCase):
    def test_old_missing_and_incomplete_backups_alert(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(m.backup_alerts(d, NOW))
            os.makedirs(f"{d}/20261223T111700Z")
            self.assertTrue(m.backup_alerts(d, NOW))
            open(f"{d}/20261223T111700Z/complete", "w").close()
            self.assertEqual(m.backup_alerts(d, NOW), [])
            self.assertTrue(m.backup_alerts(d, NOW + dt.timedelta(hours=13)))


class Text(unittest.TestCase):
    def test_values_from_visitors_cannot_inject_markup(self):
        self.assertNotRegex(m.clean('<at id=all></at>[x](https://evil.test)'), r"[<>\[\]()*`]")
        self.assertLessEqual(len(m.clean("a" * 500)), 40)

    def test_change(self):
        self.assertEqual(m.change(150, 100), "+50%")
        self.assertEqual(m.change(50, 100), "-50%")
        self.assertEqual(m.compared(5, 前一天=0, 上周同日=0), "")
        self.assertEqual(m.compared(6, 前一天=5, 上周同日=0), "（比前一天 +20%）")

    def test_sign_is_feishu_scheme(self):
        want = base64.b64encode(hmac.new(b"1700000000\nkey", b"", hashlib.sha256).digest()).decode()
        self.assertEqual(m.sign("1700000000", "key"), want)


class Daily(unittest.TestCase):
    def report(self, now):
        data = {
            "now": now, "previous": counts(), "week": counts(),
            "traffic": {"now": (10, 20), "previous": (5, 20), "week": (0, 0)},
            "sources": [("Google", 6)], "countries": [("Germany", 3)],
            "problems": {
                "url_invalid": [("not_url", 9)],
                "resolve_fail": [("youtube / BLOCKED", 30), ("x / GONE", 2)],
                "download_fail": [("tiktok / TIMEOUT", 12)],
            },
        }
        return m.daily_text(data, SPEC)

    def test_ranks_top_three_by_visitors(self):
        focus = self.report(counts(url_submit=50, resolve_ok=40)).split("建议关注")[1]
        order = [focus.index(x) for x in ("BLOCKED", "TIMEOUT", "not_url")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("GONE", focus)

    def test_flags_high_invalid_share(self):
        self.assertIn("⚠️", self.report(counts(url_submit=10, url_invalid=90)))
        self.assertNotIn("⚠️", self.report(counts(url_submit=90, url_invalid=10)))

    def test_no_traffic_does_not_crash(self):
        self.assertIn("提交链接", self.report({}))


class Hourly(unittest.TestCase):
    def run_hourly(self, fetch, send):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(f"{d}/backups/20261224T000000Z")
            open(f"{d}/backups/20261224T000000Z/complete", "w").close()
            m.hourly(fetch, send, SPEC, d, NOW)
            path = f"{d}/monitor-state.json"
            if not os.path.exists(path):
                return {}
            with open(path) as file:
                return json.load(file)

    def test_unreachable_stats_alerts_instead_of_crashing(self):
        sent = []

        def fetch(*_a, **_k):
            raise OSError("down")

        self.run_hourly(fetch, lambda title, text: sent.append(text))
        self.assertEqual(len(sent), 1)

    def test_failed_send_is_retried_next_hour(self):
        def send(*_a):
            raise OSError("feishu down")

        with self.assertRaises(OSError):
            self.run_hourly(lambda *_a, **_k: [], send)

    def test_silence_alerts(self):
        self.assertIn("silent", self.run_hourly(lambda *_a, **_k: [], lambda *_a: None))


if __name__ == "__main__":
    unittest.main()
