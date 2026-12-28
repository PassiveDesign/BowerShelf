"""Pass only when every browser test in a report failed, in each browser.

For the run against the version before the fix: a test that passes there proves nothing.
Usage: all_failed.py <report.json> <browser>=<project>...
"""

import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def tests(suite: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for spec in suite.get("specs", []):
        yield from spec["tests"]
    for inner in suite.get("suites", []):
        yield from tests(inner)


def verdict(report: dict[str, Any], browsers: dict[str, str]) -> tuple[bool, list[str]]:
    """``browsers`` maps each project to the name of its browser."""
    failed = dict.fromkeys(browsers.values(), 0)
    ran = dict.fromkeys(browsers.values(), 0)
    for suite in report.get("suites", []):
        for test in tests(suite):
            browser = browsers.get(test["projectName"], test["projectName"])
            for result in test["results"]:
                if result["status"] == "skipped":
                    continue
                ran[browser] = ran.get(browser, 0) + 1
                failed[browser] = failed.get(browser, 0) + (result["status"] != "passed")
    lines = [f"BEFORE {name}: {failed[name]} of {ran[name]} failed" for name in ran]
    good = all(ran[name] and failed[name] == ran[name] for name in ran)
    # A run that could not start has no results, and an error of its own.
    return good and not report.get("errors"), lines


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    browsers = {project: name for name, project in (item.split("=") for item in sys.argv[2:])}
    good, lines = verdict(report, browsers)
    print("\n".join(lines))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
