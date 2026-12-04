"""The repository is public: workflows must not act on other people's issues."""

import pathlib
import unittest

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"


class IssueAuthors(unittest.TestCase):
    def test_the_night_runner_needs_the_owners_issue_and_comment(self):
        text = (WORKFLOWS / "claude.yml").read_text()
        self.assertIn("github.event.issue.user.login == github.repository_owner", text)
        self.assertIn("github.event.comment.user.login == github.repository_owner", text)

    def test_the_nightly_report_only_goes_to_a_trusted_issue(self):
        text = (WORKFLOWS / "nightly.yml").read_text()
        self.assertIn('.author.login == \\"app/github-actions\\"', text)
        self.assertIn(".author.login == env.OWNER", text)


if __name__ == "__main__":
    unittest.main()
