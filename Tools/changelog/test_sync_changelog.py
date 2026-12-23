# SPDX-License-Identifier: AGPL-3.0-or-later
import unittest

import yaml

from sync_changelog import append_entries, build_entry, merged_prs, new_entries

REPO = "JamboreeStation/Jamboree-Station"
WHEN = "2026-12-21T17:11:21Z"
ORIGINAL = """Name: Jamboreelog
Order: -1
Entries:
- author: Example
  changes:
    - type: Fix
      message: Previously published
  id: 198
  time: '2026-11-24T17:11:39.0000000+00:00'
"""


def pr(number=421, body="<!-- :cl: fake\n- add: hidden -->\n:cl: PureBreadBagel\n- fix: Wires", when=WHEN, base="master"):
    return {"number": number, "body": body, "merged_at": when, "updated_at": when or WHEN,
            "base": {"ref": base}, "user": {"login": "PureBreadBagel"}}


class SyncTests(unittest.TestCase):
    def test_append_and_repeat(self):
        old = yaml.safe_load(ORIGINAL)["Entries"]
        changes = new_entries(REPO, old, [pr()])
        self.assertEqual(changes[0]["id"], 199)
        self.assertEqual(changes[0]["changes"], [{"type": "Fix", "message": "Wires"}])
        result = append_entries(ORIGINAL, changes)
        self.assertTrue(result.startswith(ORIGINAL))
        self.assertEqual(yaml.safe_load(result)["Name"], "Jamboreelog")
        existing = yaml.safe_load(result)["Entries"]
        self.assertEqual(new_entries(REPO, existing, [pr()]), [])
        self.assertEqual(append_entries(result, []), result)

    def test_manual_recovery_without_url(self):
        entry = build_entry(REPO, pr(), 199)
        entry.pop("url")
        self.assertEqual(new_entries(REPO, [entry], [pr()]), [])

    def test_url_prevents_duplicate_even_if_description_edited(self):
        entry = build_entry(REPO, pr(), 199)
        self.assertEqual(new_entries(REPO, [entry], [pr(body=":cl: Other\n- fix: Edited")]), [])

    def test_ignore_no_header_unmerged_other_branch_and_comments(self):
        for item in [pr(body="- fix: no header"), pr(when=None), pr(base="dev"), pr(body="<!-- :cl:\n- fix: hidden -->")]:
            self.assertIsNone(build_entry(REPO, item, 199))

    def test_windows_line_endings_and_full_author_credit(self):
        entry = build_entry(REPO, pr(body=":cl: rebe83, seerofthenight (Quantum Blue)\r\n- add: Nanoboy\r\n"), 199)
        self.assertEqual(entry["author"], "rebe83, seerofthenight (Quantum Blue)")
        self.assertEqual(entry["changes"], [{"type": "Add", "message": "Nanoboy"}])

    def test_new_entries_ignore_closed_unmerged_and_other_branches(self):
        self.assertEqual(new_entries(REPO, [], [pr(when=None), pr(base="dev")]), [])

    def test_default_author_and_order(self):
        changes = new_entries(REPO, [], [pr(421, body=":cl:\n- tweak: Bath"), pr(413, when="2026-12-05T22:44:50Z")])
        self.assertEqual([c["id"] for c in changes], [0, 1])
        self.assertTrue(changes[0]["url"].endswith("/413"))
        self.assertEqual(changes[1]["author"], "PureBreadBagel")

    def test_scan_pages_and_cutoff(self):
        page1 = [pr(i) for i in range(100)]
        page2 = [pr(421), pr(408, when="2026-11-24T17:11:39Z"), pr(500, when=None)]
        def get(repo, path, **params):
            self.assertEqual(params["base"], "master")
            return {1: page1, 2: page2}[params["page"]]
        result = merged_prs(REPO, get=get)
        self.assertEqual(len(result), 101)
        self.assertNotIn(408, [x["number"] for x in result])
        self.assertNotIn(500, [x["number"] for x in result])

    def test_manual_specific_pr_rejects_unmerged(self):
        with self.assertRaises(ValueError):
            merged_prs(REPO, 421, get=lambda *args: pr(when=None))

    def test_duplicate_ids_rejected(self):
        entry = build_entry(REPO, pr(), 199)
        with self.assertRaises(ValueError):
            new_entries(REPO, [entry, entry], [])


if __name__ == "__main__":
    unittest.main()
