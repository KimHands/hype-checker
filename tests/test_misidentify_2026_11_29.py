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
    {"name": "superpowers", "source": {"source": "url", "url": "https://github.com/obra/superpowers.git"}},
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

    def sources(self, term, items):
        return FakeSources({MARKETPLACE_PATH: encoded(json.dumps(MARKETPLACE)), search(term): {"items": items}})

    def test_bundled_plugin_points_at_the_marketplace(self):
        sources = self.sources("frontend design", [
            repo("daviatkea/frontend-design", 17, "2024-01-12T00:00:00Z"),
            repo("wilwaldon/Claude-Code-Frontend-Design-Toolkit", 1302)])
        result = resolve(entity("Frontend Design", "plugin"), sources)
        top = result["candidates"][0]
        self.assertEqual((result["status"], top["identifier"]), ("resolved", "anthropics/claude-plugins-official"))
        self.assertIn("plugins/frontend-design", " ".join(top["evidence"]))

    def test_external_plugin_points_at_its_own_repo(self):
        sources = self.sources("superpowers", [repo("obra/superpowers", 316574), repo("x/superpowers-zh", 8532)])
        result = resolve(entity("Superpowers", "plugin"), sources)
        self.assertEqual((result["status"], result["candidates"][0]["identifier"]), ("resolved", "obra/superpowers"))
        self.assertEqual(len([c for c in result["candidates"] if c["identifier"] == "obra/superpowers"]), 1)

    def test_marketplace_is_read_once_per_run(self):
        sources = self.sources("frontend design", [])
        sources.gh_map[search("code simplifier")] = {"items": []}
        resolve(entity("Frontend Design", "plugin"), sources)
        resolve(entity("Code Simplifier", "plugin"), sources)
        self.assertEqual(sources.gh_calls.count(MARKETPLACE_PATH), 1)

    def test_whole_spoken_name_must_match_not_the_core_word(self):
        """eval 2026-08-23-figma-connector-ppt: 'Claude Figma Connector' is a claude.ai connector, not the
        marketplace plugin 'figma', though its search term shrinks to 'figma'."""
        sources = FakeSources({MARKETPLACE_PATH: encoded(json.dumps({"plugins": [
            {"name": "figma", "source": {"source": "url", "url": "https://github.com/figma/mcp-server-guide"}}]})),
            search("figma"): {"items": [repo("arnemolland/figma", 28)]}})
        result = resolve(entity("Claude Figma Connector", "plugin"), sources)
        self.assertNotIn("figma/mcp-server-guide", [c["identifier"] for c in result["candidates"]])

    def test_plugin_word_in_the_spoken_name_is_ignored(self):
        sources = self.sources("frontend design", [])
        result = resolve(entity("Frontend Design 플러그인", "plugin", latin="Frontend Design Plugin"), sources)
        self.assertEqual(result["candidates"][0]["identifier"], "anthropics/claude-plugins-official")

    def test_skills_and_repos_do_not_read_the_marketplace(self):
        sources = self.sources("frontend design", [])
        resolve(entity("Frontend Design", "skill"), sources)
        self.assertNotIn(MARKETPLACE_PATH, sources.gh_calls)


class ScreenLinkTest(unittest.TestCase):
    """C: a skill inside a collection repo, as the reel's screen showed it (server bundle 11-22)."""

    SCREEN = ("skills.sh find-skills vercel-labs/skills hyperframes-cli heygen-com/hyperframes "
              "https://github.com/vercel-labs/skills skills/find-skills/")

    def test_collection_link_with_skill_path_attaches(self):
        [linked] = attach_written_repos([entity("find-skills", "skill")], "", screen=self.SCREEN)
        self.assertEqual(linked["written_repo"], "vercel-labs/skills")

    def test_collection_link_without_skill_path_does_not_attach(self):
        [linked] = attach_written_repos([entity("find-skills", "skill")], "",
                                        screen="https://github.com/vercel-labs/skills")
        self.assertNotIn("written_repo", linked)

    def test_sole_screen_link_is_not_pinned_on_an_unnamed_tool(self):
        [linked] = attach_written_repos([entity("Obscura", "repo")], "", screen="https://github.com/a/unrelated")
        self.assertNotIn("written_repo", linked)

    def test_caption_sole_link_rule_unchanged(self):
        [linked] = attach_written_repos([entity("Pocket HWP", "product")], "github.com/a/pocket-hwp")
        self.assertEqual(linked["written_repo"], "a/pocket-hwp")


OPENSCREEN_README = ("> [!Note]\n> OpenScreen is now archived and no longer maintained. if you are looking for "
                     "something similar, checkout : https://github.com/getopenscreen/openscreen maintained by some "
                     "folks\n<a href=\"https://trendshift.io/repositories/17427\">")


class ArchivedSuccessorTest(unittest.TestCase):
    """D: an archived original whose README hands over to a new repo (OpenScreen)."""

    def sources(self, readme=OPENSCREEN_README, successor=None):
        items = [repo("siddharthvaddem/openscreen", 40041, "2025-01-01T00:00:00Z", archived=True),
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

    def test_archived_successor_is_not_followed(self):
        sources = self.sources(successor=repo("getopenscreen/openscreen", 8335, archived=True))
        self.assertEqual(resolve(entity("OpenScreen", "repo"), sources)["status"], "ambiguous")

    def test_readme_reads_are_capped(self):
        items = [repo(f"o{i}/openscreen", 100 + i, archived=True) for i in range(5)]
        sources = FakeSources({search("openscreen"): {"items": items}})
        resolve(entity("OpenScreen", "repo"), sources)
        self.assertLessEqual(sum(p.endswith("/readme") for p in sources.gh_calls), 2)


if __name__ == "__main__":
    unittest.main()
