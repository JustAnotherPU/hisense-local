import os
import re
import unittest

from hisense_local import bridge

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as fh:
        return fh.read()


class VersionTest(unittest.TestCase):
    """The image ships the package only, so the code keeps its own copy of the version."""

    def test_code_config_and_changelog_agree(self):
        config = re.search(r'^version:\s*"([^"]+)"', read("addon", "config.yaml"), re.M).group(1)
        changelog = re.search(r"^## (\S+)", read("CHANGELOG.md"), re.M).group(1)
        self.assertEqual(bridge.VERSION, config)
        self.assertEqual(changelog, config)


if __name__ == "__main__":
    unittest.main()
