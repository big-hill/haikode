"""Run the full suite, including the wiring audit, without failure exemptions."""

import sys
import unittest


def main() -> int:
    suite = unittest.TestLoader().discover("tests")
    result = unittest.TextTestRunner(verbosity=1, buffer=True).run(suite)
    return 0 if result.testsRun and result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
