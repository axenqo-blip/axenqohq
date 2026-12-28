"""Compatibility entry point: runs the full backend suite in tests/."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

if __name__ == "__main__":
    unittest.main(module=None, argv=["test_accounts", "tests.test_backend", "tests.test_chat"], verbosity=1)
