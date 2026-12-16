import contextlib
import gzip
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import export

# Stands in for the third-party txcx.py: the tests never call it.
sys.modules["txcx"] = types.SimpleNamespace(UA="test-agent", get_hanzi_page=None)
import fetch  # noqa: E402

PAGE = """<html><body><div>拼音：x</div><div>部首：月部</div><div>总笔画：10</div>
<div>汉字结构：左右结构</div><div>统一码：{:04X}</div><h2>基本字义</h2><p>义</p></body></html>"""


def page(char, **_):
    return PAGE.format(ord(char))


def record(char, **fields):
    return {"char": char, "source": "page", "pinyin": ["x"], "radical": "月", "strokes": 10,
            "sections": {"基本字义": "义"}, **fields}


def not_found(char, **_):
    error = OSError("not found")  # shaped like requests.HTTPError
    error.response = types.SimpleNamespace(status_code=404)
    raise error


class FetchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.out = root / "data"
        self.sleep = mock.Mock()
        for target, value in [("fetch.PAGES", root / "pages"), ("fetch.SAVED", root / "saved"),
                              ("fetch.CACHE", root), ("fetch.time.sleep", self.sleep),
                              ("fetch.opendata.common_chars", lambda: list("朗明达好"))]:
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_fetch(self, *argv, site=page):
        output = io.StringIO()
        with mock.patch("fetch.get_hanzi_page", side_effect=site) as api:
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                fetch.run(fetch.parse_args([*argv, "--out", str(self.out)]))
        self.output = output.getvalue()
        return [call.args[0] for call in api.call_args_list]

    def export(self, run=export.export, **options):
        root = self.out.parent
        with mock.patch("export.CACHE", root), mock.patch("export.PAGES", root / "pages"), \
                mock.patch("export.SAVED", root / "saved"), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            run(self.out, **options)
        return output.getvalue()

    def saved(self, char):
        return export.load(self.out / "txcx")[char]

    def stored(self, source="txcx"):
        return export.stored(self.out / source)

    def index(self):
        data = json.loads((self.out / "txcx" / "index.json").read_text(encoding="utf-8"))
        return sorted(row[0] for row in data["rows"])

    def test_requests_only_missing_characters(self):
        self.assertEqual(self.run_fetch("朗明"), ["朗", "明"])
        self.assertEqual(self.run_fetch("朗明达"), ["达"])
        self.assertEqual(self.stored(), set("朗明达"))
        self.assertEqual(self.index(), sorted("朗明达"))

    def test_downloads_are_stored_as_they_arrive(self):
        seen = []

        def site(char, **_):
            seen.append(self.stored())
            return page(char)

        self.run_fetch("朗明达", site=site)
        self.assertEqual(seen, [set(), {"朗"}, set("朗明")])

    def test_random_takes_unstored_up_to_n(self):
        self.run_fetch("朗明")
        self.assertEqual(sorted(self.run_fetch("-n", "9")), sorted("达好"))
        self.assertEqual(self.run_fetch("-n", "9"), [])

    def test_cache_serves_a_new_folder(self):
        self.run_fetch("朗")
        self.out = self.out.with_name("other")
        self.assertEqual(self.run_fetch("朗"), [])
        self.assertEqual(self.stored(), {"朗"})

    def test_404_is_cached(self):
        self.assertEqual(self.run_fetch("朗", site=not_found), ["朗"])
        self.assertEqual(self.run_fetch("朗"), [])
        self.assertEqual(self.stored(), set())

    def test_bad_page_stops_and_keeps_earlier_records(self):
        with self.assertRaises(SystemExit):
            self.run_fetch("朗明", site=lambda c, **_: page(c) if c == "朗" else "verify you")
        self.assertEqual(self.stored(), {"朗"})

    def test_merge_keeps_records_of_others(self):
        export.merge([record("明")], self.out / "txcx")
        self.run_fetch("昍")  # same shard as 明
        self.assertEqual(self.stored(), set("明昍"))
        self.assertEqual(self.index(), sorted("明昍"))

    def test_sample_counts_as_missing(self):
        export.merge([record("达", source="sample: excerpt")], self.out / "txcx")
        self.assertEqual(self.run_fetch("达"), ["达"])

    def test_open_source(self):
        found = record("朗", codepoint="6717", source="open data")
        with mock.patch("fetch.opendata.fetch", return_value=[found]):
            self.assertEqual(self.run_fetch("朗", "--source", "open"), [])
        self.assertEqual(self.stored("open"), {"朗"})

    def test_export_keeps_full_record_over_sample(self):
        self.run_fetch("达")
        self.export()
        self.assertEqual(self.stored(), {"达"})

    def test_conflicts(self):
        old = record("朗", fetched_at="2026-02", words=["明朗"], url="u")
        for new, reason in [
            (record("朗", fetched_at="2026-02", words=["朗读"]), None),
            (record("朗", fetched_at="2026-01", words=["x"]), "older download"),
            (record("朗", fetched_at="2026-03"), "would empty words"),
            (record("朗", fetched_at="2026-03", words=["x"], sections={"方言": "a"}),
             "would empty sections.基本字义"),
            (record("朗", fetched_at="2026-03", radical=None), "missing radical"),
        ]:
            self.assertEqual(export.conflict(old, new), reason)

    def test_export_does_not_overwrite_newer_record_unless_forced(self):
        self.run_fetch("朗")
        newer = {**self.saved("朗"), "fetched_at": "9999", "note": "web import"}
        export.merge([newer], self.out / "txcx")
        self.assertIn("skipped 朗: older download", self.export())
        self.assertEqual(self.saved("朗"), newer)
        self.export(dry_run=True, force=True)
        self.assertEqual(self.saved("朗"), newer)
        self.export(force=True)
        self.assertNotIn("note", self.saved("朗"))

    def test_refresh_downloads_stored_and_keeps_good_page(self):
        self.run_fetch("朗")
        good = fetch.cached_page("朗").read_bytes()
        self.assertEqual(self.run_fetch("朗", "--refresh"), ["朗"])
        self.assertEqual(self.run_fetch("-n", "5", "--refresh"), ["朗"])
        broken = lambda c, **_: page(c).replace("部首", "部首字")
        self.run_fetch("朗", "--refresh", site=broken)
        self.assertIn("skipped 朗: missing radical", self.output)
        self.assertEqual(self.saved("朗")["radical"], "月")
        self.assertEqual(gzip.decompress(fetch.cached_page("朗").read_bytes()),
                         gzip.decompress(good))

    def test_unusable_pages_in_a_row_stop_the_run(self):
        broken = lambda c, **_: page(c).replace("部首", "部首字")
        with self.assertRaisesRegex(SystemExit, "3 unusable pages"):
            self.run_fetch("朗明达好", site=broken)
        self.assertEqual(self.stored(), set())

    def test_rebuild_refuses_to_lose_records_then_keeps_backup(self):
        self.run_fetch("朗")
        export.merge([record("明")], self.out / "txcx")  # not in the cache
        self.assertIn("明: not in cache", self.export(export.rebuild))
        self.assertEqual(self.stored(), set("朗明"))
        self.export(export.rebuild, force=True)
        self.assertIn("朗", self.stored())
        self.assertNotIn("明", self.stored())
        backup = next(self.out.glob("txcx.bak-*"))
        self.assertEqual(export.stored(backup), set("朗明"))

    def test_delays_vary_within_the_range(self):
        self.run_fetch("朗明达好", "--delay", "8", "--max-delay", "9")
        first, *pauses = [call.args[0] for call in self.sleep.call_args_list]
        self.assertEqual((first, len(pauses)), (0, 3))
        self.assertTrue(all(8 <= pause <= 9 for pause in pauses), pauses)
        self.assertEqual(len(set(pauses)), 3)
        samples = [fetch.random_delay(10, 20) for _ in range(2000)]
        self.assertTrue(10 <= min(samples) and max(samples) <= 20)
        self.assertAlmostEqual(sum(samples) / len(samples), 15, delta=0.5)
        self.assertEqual(fetch.random_delay(7, 7), 7)

    def test_delay_defaults_and_limits(self):
        args = fetch.parse_args(["朗", "--delay", "1"])
        self.assertEqual((args.delay, args.max_delay), (5, 10))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            fetch.parse_args(["朗", "--max-delay", "9"])

    def test_reports_store_total(self):
        self.run_fetch("朗明")
        self.assertIn("2 added or updated, 0 skipped, 2 characters in store", self.output)
        self.run_fetch("朗明")
        self.assertIn("nothing to fetch, 2 characters in store", self.output)
        for options in [{"dry_run": True}, {}]:  # export adds the sample 达
            self.assertIn("1 added or updated, 0 skipped, 3 characters in store",
                          self.export(**options))

    def test_items_and_random_are_exclusive(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            fetch.parse_args(["朗", "-n", "2"])


if __name__ == "__main__":
    unittest.main()
