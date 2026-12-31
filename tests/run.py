"""Runs the tests and writes the answers in plain words.   python3 tests/run.py server   (or: page)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class Told(unittest.TestResult):
    lines = []

    def say(self, icon, test, why=""):
        text = test.shortDescription() or str(test)
        self.lines.append(f"{icon} {text}")
        print(f"{icon} {text}{why}", flush=True)

    def addSuccess(self, test):
        self.say("✅", test)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.say("❌", test, "\n" + self.failures[-1][1])

    def addError(self, test, err):
        super().addError(test, err)
        self.say("❌", test, "\n" + self.errors[-1][1])


result = Told()
unittest.defaultTestLoader.loadTestsFromNames(["test_" + n for n in sys.argv[1:] or ["server", "page"]]).run(result)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
        fh.write("\n".join(f"- {x}" for x in result.lines) + "\n")
print(f"\n{len(result.lines)} looked at, {len(result.failures) + len(result.errors)} went wrong")
sys.exit(not result.wasSuccessful() or not result.lines)
