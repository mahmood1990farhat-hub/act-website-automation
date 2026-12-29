import unittest
from stage import rehearse


class CompatibilityRunner(unittest.TestCase):
    def test_order_and_guards(self):
        calls = []
        def run(label, args, cwd):
            calls.append((label, cwd))
            if '-c' in args:
                compile(args[-1],label,'exec')
                self.assertIn("('act_tracking_test','/work/db')",args[-1])
            return True
        self.assertTrue(rehearse(run,'/runtime/bin/python'))
        self.assertEqual(calls, [
            ('previous_schema','/work/previous'),
            ('seed_before_upgrade','/work/backend'),
            ('upgrade_with_data','/work/backend'),
            ('role_projections','/work/backend'),
            ('old_code_read_write','/work/previous'),
            ('candidate_resume','/work/backend')])

    def test_stop_at_every_failed_step(self):
        for fail_at in range(1,7):
            calls = []
            def run(label, args, cwd):
                calls.append(label)
                return len(calls)!=fail_at
            self.assertFalse(rehearse(run,'/runtime/bin/python'))
            self.assertEqual(len(calls),fail_at)


if __name__ == '__main__':
    unittest.main()
