"""Offline contracts for user-facing documentation and screenshots."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LATEST = 'https://github.com/Cobesz/RecompDeck/releases/latest'


def anchors(text: str) -> set[str]:
    seen: dict[str, int] = {}
    result: set[str] = set()
    for heading in re.findall(r'^#{1,6}\s+(.+)$', text, re.M):
        slug = re.sub(r'[^\w\- ]', '', heading.lower().replace('`', ''))
        slug = slug.replace(' ', '-')
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        result.add(f'{slug}-{count}' if count else slug)
    return result


def documents() -> list[Path]:
    return (
        list(ROOT.glob('*.md'))
        + list((ROOT / 'docs').rglob('*.md'))
        + list((ROOT / '.github').rglob('*.md'))
    )


class DocumentationTests(unittest.TestCase):
    def test_internal_markdown_links_and_anchors(self):
        for path in documents():
            text = path.read_text(encoding='utf-8')
            for link in re.findall(r'!?\[[^\]]*\]\(([^\s)]+)\)', text):
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                target = path.parent / unquote(url.path) if url.path else path
                with self.subTest(document=str(path.relative_to(ROOT)), link=link):
                    self.assertTrue(target.is_file(), f'Missing document: {link}')
                    if target.is_file() and url.fragment and target.suffix == '.md':
                        self.assertIn(
                            unquote(url.fragment),
                            anchors(target.read_text(encoding='utf-8')),
                        )

    def test_readme_has_feature_screenshots(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for name in (
            'updates.png',
            'actions-menu.png',
            'install-list.png',
            'install.png',
            'launcher-setup.png',
            'settings.png',
            'settings-advanced.png',
            'save-sync.png',
        ):
            path = ROOT / 'docs' / 'images' / name
            with self.subTest(image=name):
                self.assertIn(f'docs/images/{name}', readme)
                self.assertTrue(path.is_file(), name)
                self.assertGreater(path.stat().st_size, 10_000, name)

    def test_readme_stays_concise(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(readme.split()), 800)
        highlights = readme.split('## Highlights', 1)[1].split('\n## ', 1)[0]
        bullets = re.findall(r'^- ', highlights, re.M)
        self.assertLessEqual(len(bullets), 6)

    def test_readme_structure_and_release_contracts(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for heading in (
            'Screenshots',
            'Highlights',
            'Requirements',
            'Install',
            'Use',
            'Support and contributions',
            'AI assistance',
            'Credits and license',
        ):
            self.assertRegex(readme, rf'(?m)^##\s+{re.escape(heading)}\s*$')
        self.assertIn(LATEST, readme)
        self.assertIn('Assets', readme)
        self.assertIn('Source code', readme)
        self.assertIn('Developer mode', readme)
        self.assertRegex(readme, r'(?i)not.*Decky Store')
        for phrase in ('RecompLauncher', 'RomM', 'RetroDECK'):
            self.assertIn(phrase, readme)
        guide = (ROOT / 'docs' / 'user-guide.md').read_text(encoding='utf-8')
        for phrase in (
            'Steam Input',
            'LB/RB',
            'L1/R1',
            'Non-Steam Games',
            'Restart Steam now',
            'Add to Steam',
            'In Steam',
            'Delete',
        ):
            self.assertIn(phrase, guide)
        self.assertIn('package_plugin.py', (ROOT / 'docs' / 'development.md').read_text(encoding='utf-8'))
        for name in ('README.md', 'docs/user-guide.md'):
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn(LATEST, text)
            self.assertIn('Assets', text)
            self.assertIn('Source code', text)

    def test_general_documentation_is_timeless(self):
        excluded = {'CHANGELOG.md', 'release-notes.md', 'NOTICE'}
        for path in documents():
            if path.name in excluded:
                continue
            text = path.read_text(encoding='utf-8')
            # RomM's minimum supported server version is an external,
            # intentionally documented requirement rather than a RecompDeck
            # release version.
            text = re.sub(r'RomM\s+5\.4\.1', 'RomM <minimum-supported>', text)
            with self.subTest(document=str(path.relative_to(ROOT))):
                self.assertNotRegex(text, r'\bv?\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?\b')
                self.assertNotRegex(text, r'recompdeck-v\d[^\s`)]*\.zip')

    def test_ai_responsibility_and_credits_are_disclosed(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for phrase in (
            'AI assistance',
            'OpenCode',
            'maintainer',
            'RecompLauncher',
            'SteamDeckHomebrew',
            'GPL-3.0-only',
            'LICENSE',
            'NOTICE',
            'SECURITY.md',
        ):
            self.assertIn(phrase, readme)
        self.assertRegex(readme.lower(), r'substantial.*ai assistance')
        self.assertIn('AI-assisted contributions', (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8'))

    def test_release_notes_are_short_and_do_not_duplicate_the_release_title(self):
        text = (ROOT / 'docs' / 'release-notes.md').read_text(encoding='utf-8')
        self.assertGreaterEqual(len(text.split()), 50)
        self.assertLessEqual(len(text.split()), 150)
        self.assertNotRegex(text, r'(?m)^#\s')
        for phrase in ('Assets', 'Decky Loader', 'RecompLauncher', 'Source code'):
            self.assertIn(phrase, text)

    def test_deckyhub_metadata_and_documentation(self):
        import json
        package = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))
        plugin = json.loads((ROOT / 'plugin.json').read_text(encoding='utf-8'))
        from recompdeck import __version__
        self.assertEqual(package.get('version'), __version__)
        self.assertEqual(package.get('repository'), 'https://github.com/Cobesz/RecompDeck')
        self.assertEqual(plugin.get('name'), 'RecompDeck')
        self.assertTrue(str(plugin.get('publish', {}).get('description') or '').strip())
        self.assertIsInstance(plugin.get('publish', {}).get('tags'), list)
        self.assertEqual(plugin.get('publish', {}).get('tags'), sorted(set(plugin['publish']['tags'])))
        release = (ROOT / 'docs' / 'releasing.md').read_text(encoding='utf-8')
        for phrase in ('DeckyHub', 'repository', 'tag', 'plugin ZIP'):
            self.assertIn(phrase, release)
        ci = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text(encoding='utf-8')
        self.assertIn('Validate version markers', ci)
        self.assertIn('scripts/check_version.py', ci)
        self.assertIn('Cobesz/RecompDeck', ci)
        release_workflow = (ROOT / '.github' / 'workflows' / 'release.yml').read_text(encoding='utf-8')
        self.assertIn('./.github/workflows/ci.yml', release_workflow)
        self.assertIn('sha256sum', release_workflow)
        self.assertIn('docs/release-notes.md', release_workflow)
        codeql = (ROOT / '.github' / 'workflows' / 'codeql.yml').read_text(encoding='utf-8')
        self.assertIn('codeql-action/init@', codeql)
        self.assertIn('codeql-action/analyze@', codeql)
        self.assertIn('python', codeql)
        self.assertIn('javascript-typescript', codeql)
        dependabot = (ROOT / '.github' / 'dependabot.yml').read_text(encoding='utf-8')
        self.assertIn('package-ecosystem: "npm"', dependabot)
        self.assertIn('package-ecosystem: "github-actions"', dependabot)
        self.assertIn('npm-production-minor-patch', dependabot)
        self.assertIn('npm-development-minor-patch', dependabot)
        automation = (ROOT / '.github' / 'workflows' / 'dependabot.yml').read_text(encoding='utf-8')
        self.assertIn('dependabot/fetch-metadata@', automation)
        self.assertIn('security-release', automation)
        self.assertIn('release-pending', automation)
        self.assertIn('maintenance-release', automation)
        train = (ROOT / '.github' / 'workflows' / 'release-train.yml').read_text(encoding='utf-8')
        self.assertIn('scripts/release_train.py', train)
        self.assertIn('cron:', train)
        releasing = (ROOT / 'docs' / 'releasing.md').read_text(encoding='utf-8')
        self.assertIn('AUTOMATION_TOKEN', releasing)

    def test_easy_setup_deletion_and_launcher_setup_are_documented(self):
        plain = lambda name: re.sub(r'\s+', ' ', (ROOT / name).read_text(encoding='utf-8'))
        readme = plain('README.md')
        guide = plain('docs/user-guide.md')
        for phrase in ('Easy Install', 'Recomps', 'Emulated games', 'RecompLauncher'):
            with self.subTest(document='README.md', phrase=phrase):
                self.assertIn(phrase, readme)
        for phrase in ('Easy Install', 'Recomps', 'Emulated games', 'In Steam', 'Delete', 'RecompLauncher'):
            with self.subTest(document='docs/user-guide.md', phrase=phrase):
                self.assertIn(phrase, guide)
        self.assertIn('/launcher/version.json', (ROOT / 'docs' / 'development.md').read_text(encoding='utf-8'))
        self.assertIn('onboarding', guide.lower())
        self.assertIn('Open RecompLauncher setup window', guide)
        self.assertNotIn('Finish setup in Game Mode', guide)
        self.assertNotIn('Finish setup with defaults', guide)
        compatibility = plain('docs/compatibility.md')
        self.assertIn('welcome setup window', compatibility)
        self.assertNotIn('Finish setup in Game Mode', compatibility)
        self.assertNotIn('switch to Desktop Mode', readme)
        self.assertNotIn('switch to Desktop Mode', guide)

    def test_no_public_agent_instructions(self):
        for name in (
            'AGENTS.md',
            'CLAUDE.md',
            'GEMINI.md',
            '.cursorrules',
            '.github/copilot-instructions.md',
            '.claude',
            '.cursor/rules',
        ):
            self.assertFalse((ROOT / name).exists(), name)


if __name__ == '__main__':
    unittest.main()
