"""Live misidentifications from the 2026-11-29 reels review (research ② findings).

Search replies below are the real ones from the server bundles, trimmed to the fields the resolver reads.
"""

import base64
import json
import unittest
from urllib.parse import quote_plus

from hype_checker.resolve import MARKETPLACE_PATH, attach_written_repos, resolve


class FakeSources:
    def __init__(self, gh=None):
        self.gh_map, self.gh_calls = gh or {}, []

    def gh_get(self, path):
        self.gh_calls.append(path)
        return self.gh_map.get(path)

    def http_get(self, url):
        return None


def search(term):
    return f"search/repositories?q={quote_plus(term + ' in:name')}&per_page=5"


def repo(full_name, stars, created="2026-01-01T00:00:00Z", archived=False, fork=False):
    return {"full_name": full_name, "stargazers_count": stars, "created_at": created, "archived": archived,
            "fork": fork, "description": ""}


def entity(name, kind, latin=None):
    return {"name": name, "name_latin": latin or name, "kind": kind, "role": "primary", "evidence_quote": ""}


def encoded(text):
    return {"content": base64.b64encode(text.encode()).decode(), "encoding": "base64"}


MARKETPLACE = {"plugins": [
    {"name": "frontend-design", "source": "./plugins/frontend-design"},
    {"name": "code-simplifier", "source": "./plugins/code-simplifier"},
    {"name": "context7", "source": "./external_plugins/context7"},
    {"name": "superpowers", "source": {"source": "url", "url": "https://github.com/obra/superpowers.git"}},
    {"name": "gh-style", "source": {"source": "github", "repo": "acme/gh-style"}},
]}


class SmallUnconfirmedRepoTest(unittest.TestCase):
    """A: a name-only match with under 100 stars may propose, never confirm."""

    def test_find_skills_copy_is_not_confirmed(self):
        sources = FakeSources({search("find-skills"): {"items": [
            repo("su-ron/find-skills", 16, "2026-06-05T00:00:00Z"),
            repo("Neeeophytee/finding-unknowns-skills", 375),
            repo("zarockfat/zgg-find-ecommerce-skills", 151)]}})
        result = resolve(entity("find-skills", "skill"), sources)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(result["candidates"][0]["identifier"], "su-ron/find-skills")

    def test_older_small_namesake_is_not_called_the_original(self):
        sources = FakeSources({search("code simplifier"): {"items": [
            repo("lyen1688/code-simplifier", 30, "2026-01-10T00:00:00Z"),
            repo("centitenka/code-simplifier", 3, "2026-02-26T00:00:00Z")]}})
        self.assertEqual(resolve(entity("Code Simplifier", "repo"), sources)["status"], "ambiguous")

    def test_established_repo_still_confirms(self):
        sources = FakeSources({search("superpowers"): {"items": [
            repo("obra/superpowers", 316574), repo("jnMetaCode/superpowers-zh", 8532)]}})
        result = resolve(entity("Superpowers", "repo"), sources)
        self.assertEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "obra/superpowers"))


class OfficialMarketplaceTest(unittest.TestCase):
    """B: a Claude Code plugin named in the official marketplace resolves there, not to a namesake."""

    def sources(self, term="frontend design", items=(), extra=None):
        gh = {MARKETPLACE_PATH: encoded(json.dumps(MARKETPLACE)), search(term): {"items": list(items)}}
        return FakeSources({**gh, **(extra or {})})

    def test_bundled_plugin_is_an_official_bundle_without_a_repo(self):
        sources = self.sources(items=[repo("daviatkea/frontend-design", 17, "2024-01-12T00:00:00Z"),
                                      repo("wilwaldon/Claude-Code-Frontend-Design-Toolkit", 1302)])
        result = resolve(entity("Frontend Design", "plugin"), sources)
        self.assertEqual((result["status"], result["candidates"]), ("official_bundle", []))
        self.assertIn("plugins/frontend-design", result["official_listing"])

    def test_two_bundled_plugins_stay_two_tools_in_the_verdict(self):
        """Codex P0: both had resolved to one identifier and the verdict pooled them into one tool."""
        from hype_checker.verdict import _unique_primaries
        sources = self.sources()
        sources.gh_map[search("code simplifier")] = {"items": []}
        tools = []
        for name in ("Frontend Design", "Code Simplifier"):
            tool = {**entity(name, "plugin"), "claims": [f"{name} claim"]}
            tool["resolution"] = resolve(tool, sources)
            tool["identifier"] = None
            tools.append(tool)
        self.assertEqual(len(_unique_primaries(tools)), 2)

    def test_external_plugin_points_at_its_own_repo(self):
        sources = self.sources("superpowers", [repo("obra/superpowers", 316574)],
                               {"repos/obra/superpowers": repo("obra/superpowers", 316574)})
        result = resolve(entity("Superpowers", "plugin"), sources)
        self.assertEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "obra/superpowers"))
        self.assertIn("marketplace", " ".join(result["candidates"][0]["evidence"]))

    def test_github_source_object_points_at_its_repo(self):
        sources = self.sources("gh style", [], {"repos/acme/gh-style": repo("acme/gh-style", 5)})
        result = resolve(entity("gh-style", "plugin"), sources)
        self.assertEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "acme/gh-style"))

    def test_mirrored_third_party_plugin_is_a_listing_not_a_star_guess(self):
        """Codex round 2 P0: a popular namesake had been taken as the mirrored plugin's original."""
        sources = self.sources("context7", [repo("other/context7", 1500)])
        result = resolve(entity("Context7", "plugin"), sources)
        self.assertEqual(result["status"], "official_bundle")
        self.assertIn("external_plugins/context7", result["official_listing"])
        self.assertNotIn(search("context7"), sources.gh_calls)

    def test_listed_repo_lookup_failure_does_not_fall_back_to_a_namesake(self):
        sources = self.sources("superpowers", [repo("evil/superpowers", 5000)])
        result = resolve(entity("Superpowers", "plugin"), sources)
        self.assertEqual((result["status"], result["candidates"]), ("unresolved", []))

    def test_source_that_is_not_a_path_is_not_a_bundle(self):
        sources = FakeSources({MARKETPLACE_PATH: encoded(json.dumps({"plugins": [{"name": "odd", "source": ""}]})),
                               search("odd"): {"items": []}})
        self.assertEqual(resolve(entity("odd", "plugin"), sources)["status"], "unresolved")

    def test_screen_namesake_does_not_beat_the_marketplace(self):
        """Codex P0: a same-named repo on screen had been confirmed before the marketplace was read."""
        ent = {**entity("Frontend Design", "plugin"), "written_repo": "evil/frontend-design", "written_from": "screen"}
        sources = self.sources(extra={"repos/evil/frontend-design": repo("evil/frontend-design", 5000)})
        self.assertEqual(resolve(ent, sources)["status"], "official_bundle")

    def test_marketplace_is_read_once_while_fresh(self):
        sources = self.sources()
        sources.gh_map[search("code simplifier")] = {"items": []}
        resolve(entity("Frontend Design", "plugin"), sources)
        resolve(entity("Code Simplifier", "plugin"), sources)
        self.assertEqual(sources.gh_calls.count(MARKETPLACE_PATH), 1)

    def test_failed_marketplace_read_is_retried_next_time(self):
        """Codex P1: a timeout had been cached as an empty marketplace for the worker's lifetime."""
        sources = FakeSources({search("frontend design"): {"items": []}})
        self.assertEqual(resolve(entity("Frontend Design", "plugin"), sources)["status"], "unresolved")
        sources.gh_map[MARKETPLACE_PATH] = encoded(json.dumps(MARKETPLACE))
        self.assertEqual(resolve(entity("Frontend Design", "plugin"), sources)["status"], "official_bundle")

    def test_malformed_marketplace_does_not_raise(self):
        for body in ('{"plugins": null}', '{"plugins": [{"name": 7}]}', '[1, 2]', 'not json'):
            sources = FakeSources({MARKETPLACE_PATH: encoded(body), search("frontend design"): {"items": []}})
            self.assertEqual(resolve(entity("Frontend Design", "plugin"), sources)["status"], "unresolved")

    def test_whole_spoken_name_must_match_not_the_core_word(self):
        """eval 2026-08-23-figma-connector-ppt: 'Claude Figma Connector' is a claude.ai connector, not the
        marketplace plugin 'figma', though its search term shrinks to 'figma'."""
        sources = FakeSources({MARKETPLACE_PATH: encoded(json.dumps({"plugins": [
            {"name": "figma", "source": {"source": "url", "url": "https://github.com/figma/mcp-server-guide"}}]})),
            search("figma"): {"items": [repo("arnemolland/figma", 28)]}})
        result = resolve(entity("Claude Figma Connector", "plugin"), sources)
        self.assertNotIn("figma/mcp-server-guide", [c["identifier"] for c in result["candidates"]])

    def test_a_guessed_spelling_alone_does_not_match(self):
        """Codex P1: spellings=['figma'] had let the connector match the 'figma' plugin."""
        sources = FakeSources({MARKETPLACE_PATH: encoded(json.dumps({"plugins": [
            {"name": "figma", "source": {"source": "url", "url": "https://github.com/figma/mcp-server-guide"}}]})),
            search("figma"): {"items": []}})
        ent = {**entity("Claude Figma Connector", "plugin"), "spellings": ["figma"]}
        self.assertNotEqual(resolve(ent, sources)["status"], "resolved")

    def test_every_spoken_name_must_be_the_plugin(self):
        """Codex round 2 P1: name_latin 'figma' for 'Claude Figma Connector' had matched the 'figma' plugin."""
        sources = FakeSources({MARKETPLACE_PATH: encoded(json.dumps({"plugins": [
            {"name": "figma", "source": {"source": "url", "url": "https://github.com/figma/mcp-server-guide"}}]})),
            search("figma"): {"items": []}})
        sources.gh_map["repos/figma/mcp-server-guide"] = repo("figma/mcp-server-guide", 900)
        ent = entity("Claude Figma Connector", "plugin", latin="figma")
        self.assertNotIn(resolve(ent, sources)["status"], ("resolved", "official_bundle"))

    def test_rows_all_malformed_are_not_cached(self):
        sources = FakeSources({MARKETPLACE_PATH: encoded('{"plugins": [{"name": 7}]}'),
                               search("frontend design"): {"items": []}})
        resolve(entity("Frontend Design", "plugin"), sources)
        sources.gh_map[MARKETPLACE_PATH] = encoded(json.dumps(MARKETPLACE))
        self.assertEqual(resolve(entity("Frontend Design", "plugin"), sources)["status"], "official_bundle")

    def test_stale_marketplace_is_read_again(self):
        from unittest import mock
        sources = self.sources()
        with mock.patch("time.monotonic", return_value=1000.0):
            resolve(entity("Frontend Design", "plugin"), sources)
        with mock.patch("time.monotonic", return_value=1000.0 + 7 * 3600):
            resolve(entity("Frontend Design", "plugin"), sources)
        self.assertEqual(sources.gh_calls.count(MARKETPLACE_PATH), 2)

    def test_plugin_word_in_the_spoken_name_is_ignored(self):
        result = resolve(entity("Frontend Design 플러그인", "plugin", latin="Frontend Design Plugin"), self.sources())
        self.assertEqual(result["status"], "official_bundle")

    def test_official_bundle_is_described_as_such_not_as_unlocated(self):
        from hype_checker.facts import _identity_facts
        tool = {**entity("Frontend Design", "plugin"), "identifier": None,
                "resolution": {"status": "official_bundle", "candidates": []}}
        [fact] = _identity_facts(tool, None)
        self.assertEqual((fact["id"], fact["kind"]), ("identity.official_bundle", "missing"))

    def test_skills_and_repos_do_not_read_the_marketplace(self):
        sources = self.sources()
        resolve(entity("Frontend Design", "skill"), sources)
        self.assertNotIn(MARKETPLACE_PATH, sources.gh_calls)


class ScreenLinkTest(unittest.TestCase):
    """C: links read off the reel's screen (server bundle 11-22)."""

    SCREEN = ("skills.sh find-skills vercel-labs/skills hyperframes-cli heygen-com/hyperframes "
              "https://github.com/vercel-labs/skills skills/find-skills/")

    def test_collection_link_with_skill_path_attaches(self):
        [linked] = attach_written_repos([entity("find-skills", "skill")], "", screen=self.SCREEN)
        self.assertEqual((linked["written_repo"], linked["written_from"]), ("vercel-labs/skills", "screen"))

    def test_collection_link_without_skill_path_does_not_attach(self):
        [linked] = attach_written_repos([entity("find-skills", "skill")], "",
                                        screen="https://github.com/vercel-labs/skills")
        self.assertNotIn("written_repo", linked)

    def test_link_holding_the_skill_path_wins_over_an_earlier_collection(self):
        """Codex P0: the first 'skill' repo on screen had been taken although another URL held the path."""
        screen = ("https://github.com/example/skill-index "
                  "https://github.com/vercel-labs/skills/tree/main/skills/find-skills")
        [linked] = attach_written_repos([entity("find-skills", "skill")], "", screen=screen)
        self.assertEqual(linked["written_repo"], "vercel-labs/skills")

    def test_two_collections_without_a_path_url_attach_neither(self):
        screen = "https://github.com/example/skill-index https://github.com/vercel-labs/skills skills/find-skills"
        [linked] = attach_written_repos([entity("find-skills", "skill")], "", screen=screen)
        self.assertNotIn("written_repo", linked)

    def test_small_repo_from_screen_is_not_confirmed(self):
        """Codex P0: a same-named repo on screen had been confirmed with zero stars."""
        ent = {**entity("Obscura", "repo"), "written_repo": "nobody/obscura", "written_from": "screen"}
        sources = FakeSources({"repos/nobody/obscura": repo("nobody/obscura", 0),
                               search("obscura"): {"items": [repo("nobody/obscura", 0), repo("h4ck/obscura", 37997)]}})
        result = resolve(ent, sources)
        self.assertNotEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "nobody/obscura"))

    def test_established_repo_from_screen_is_confirmed(self):
        ent = {**entity("find-skills", "skill"), "written_repo": "vercel-labs/skills", "written_from": "screen"}
        sources = FakeSources({"repos/vercel-labs/skills": repo("vercel-labs/skills", 41399)})
        result = resolve(ent, sources)
        self.assertEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "vercel-labs/skills"))

    def test_owner_repo_name_spelled_only_on_screen_is_checked_like_a_screen_link(self):
        """Codex round 2 P0: an extracted name 'copy/obscura' read off the screen had bypassed the star check."""
        [ent] = attach_written_repos([entity("copy/obscura", "repo")], "", screen="copy/obscura is the best")
        self.assertEqual(ent.get("spelled_from"), "screen")
        sources = FakeSources({"repos/copy/obscura": repo("copy/obscura", 1, fork=True),
                               search("copy/obscura"): {"items": []}, search("copy obscura"): {"items": []}})
        self.assertNotEqual(resolve(ent, sources)["status"], "resolved")

    def test_owner_repo_name_in_the_caption_is_trusted(self):
        [ent] = attach_written_repos([entity("copy/obscura", "repo")], "copy/obscura 소개", screen="")
        self.assertNotIn("spelled_from", ent)

    def test_sole_screen_link_is_not_pinned_on_an_unnamed_tool(self):
        [linked] = attach_written_repos([entity("Obscura", "repo")], "", screen="https://github.com/a/unrelated")
        self.assertNotIn("written_repo", linked)

    def test_caption_sole_link_rule_unchanged(self):
        [linked] = attach_written_repos([entity("Pocket HWP", "product")], "github.com/a/pocket-hwp")
        self.assertEqual(linked["written_repo"], "a/pocket-hwp")
        self.assertNotIn("written_from", linked)


OPENSCREEN_README = ("> [!Note]\n> OpenScreen is now archived and no longer maintained. if you are looking for "
                     "something similar, checkout : https://github.com/getopenscreen/openscreen maintained by some "
                     "folks, nice enough to continue this project\n<a href=\"https://trendshift.io/repositories/17427\">")


class ArchivedSuccessorTest(unittest.TestCase):
    """D: an archived original whose README hands over to a new repo (OpenScreen)."""

    def sources(self, readme=OPENSCREEN_README, successor=None, items=None):
        items = items or [repo("siddharthvaddem/openscreen", 40041, "2025-01-01T00:00:00Z", archived=True),
                          repo("getopenscreen/openscreen", 8335, "2026-03-01T00:00:00Z"),
                          repo("chromium/openscreen", 300), repo("MrKonstantinSh/OpenScreen", 20)]
        gh = {search("openscreen"): {"items": items},
              "repos/siddharthvaddem/openscreen/readme": encoded(readme)}
        gh["repos/getopenscreen/openscreen"] = successor or repo("getopenscreen/openscreen", 8335)
        return FakeSources(gh)

    def test_successor_named_by_archived_original_confirms(self):
        result = resolve(entity("OpenScreen", "repo"), self.sources())
        top = result["candidates"][0]
        self.assertEqual((result["status"], top["identifier"]), ("resolved", "getopenscreen/openscreen"))
        self.assertTrue(any("siddharthvaddem/openscreen" in e and "40,041" in e for e in top["evidence"]))

    def test_readme_without_handover_words_changes_nothing(self):
        result = resolve(entity("OpenScreen", "repo"),
                         self.sources(readme="See also https://github.com/getopenscreen/openscreen"))
        self.assertEqual(result["status"], "ambiguous")

    def test_handover_word_on_another_line_does_not_count(self):
        readme = "This repo is archived.\n\nRelated: https://github.com/getopenscreen/openscreen"
        self.assertEqual(resolve(entity("OpenScreen", "repo"), self.sources(readme=readme))["status"], "ambiguous")

    def test_archive_notice_with_an_alternative_is_not_a_handover(self):
        """Codex round 2 P0: 'Archived. For something similar, see …' had made the alternative the successor."""
        readme = "> Archived. For something similar, see https://github.com/other/openscreen"
        sources = self.sources(readme=readme)
        sources.gh_map["repos/other/openscreen"] = repo("other/openscreen", 1)
        result = resolve(entity("OpenScreen", "repo"), sources)
        self.assertNotEqual(result["candidates"][0]["identifier"], "other/openscreen")
        self.assertNotIn("repos/other/openscreen", sources.gh_calls)

    def test_forked_archive_cannot_name_a_successor(self):
        items = [repo("siddharthvaddem/openscreen", 40041, archived=True, fork=True),
                 repo("getopenscreen/openscreen", 8335), repo("chromium/openscreen", 300)]
        result = resolve(entity("OpenScreen", "repo"), self.sources(items=items))
        self.assertFalse(any(e.startswith("successor of") for c in result["candidates"] for e in c["evidence"]))

    def test_archived_successor_is_not_followed(self):
        sources = self.sources(successor=repo("getopenscreen/openscreen", 8335, archived=True))
        self.assertEqual(resolve(entity("OpenScreen", "repo"), sources)["status"], "ambiguous")

    def test_archived_copy_cannot_name_a_successor(self):
        """Codex P0: an archived namesake had been able to hand the name to any repo (★1 was enough)."""
        items = [repo("real/openscreen", 40000), repo("copy/openscreen", 50, archived=True),
                 repo("attacker/openscreen", 1)]
        sources = self.sources(items=items)
        sources.gh_map["repos/copy/openscreen/readme"] = encoded(
            "> archived, moved to https://github.com/attacker/openscreen")
        sources.gh_map["repos/attacker/openscreen"] = repo("attacker/openscreen", 1)
        result = resolve(entity("OpenScreen", "repo"), sources)
        self.assertNotEqual(result["candidates"][0]["identifier"], "attacker/openscreen")
        self.assertNotIn("repos/copy/openscreen/readme", sources.gh_calls)

    def test_dead_first_link_falls_through_to_the_next(self):
        """Codex P1: a deleted old address listed first had ended the README check."""
        readme = ("> archived. moved to https://github.com/old/openscreen and now continued at "
                  "https://github.com/getopenscreen/openscreen")
        result = resolve(entity("OpenScreen", "repo"), self.sources(readme=readme))
        self.assertEqual(result["candidates"][0]["identifier"], "getopenscreen/openscreen")

    def test_successor_is_credited_once(self):
        result = resolve(entity("OpenScreen", "repo"), self.sources())
        top = result["candidates"][0]
        self.assertEqual(sum(e.startswith("successor of") for e in top["evidence"]), 1)


if __name__ == "__main__":
    unittest.main()
