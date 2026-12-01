#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_workflows import TestMelioraWorkflows
from tests.test_master_enhancements import TestMasterEnhancements
from tests.test_ui_branding import TestUIBranding

def run_all_tests():
    print("=" * 60)
    print("MELIORA – Automated Test Suite (All Critical Workflows & Master Enhancements)")
    print("=" * 60)

    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    suite.addTests(loader.loadTestsFromTestCase(TestMelioraWorkflows))
    suite.addTests(loader.loadTestsFromTestCase(TestMasterEnhancements))
    suite.addTests(loader.loadTestsFromTestCase(TestUIBranding))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    if result.wasSuccessful():
        print("\n" + "=" * 60)
        print("ALL MELIORA CRITICAL WORKFLOW TESTS PASSED SUCCESSFULLY!")
        print("=" * 60)
        sys.exit(0)
    else:
        print("\nTEST FAILURES DETECTED!")
        sys.exit(1)

if __name__ == "__main__":
    run_all_tests()

