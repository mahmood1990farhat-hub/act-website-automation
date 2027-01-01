"""Local synthetic rollback and release guard checks."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import activate as a


class SwitchTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.drafts={n:("file "+n).encode() for n in a.UNITS}
        for n in a.UNITS:
            (self.root/("act-"+n+".service.d")).mkdir()
        self.old={n:"/old" for n in a.UNITS}
        self.new={n:"/new" for n in a.UNITS}

    def test_override_round_trip(self):
        a.put_overrides(self.drafts,self.root)
        self.assertEqual(len(list(self.root.rglob(a.NAME))),4)
        a.remove_overrides(self.drafts,self.root)
        self.assertFalse(list(self.root.rglob(a.NAME)))

    def test_existing_override_untouched(self):
        p=self.root/"act-schedule.service.d"/a.NAME
        p.write_bytes(b"other")
        with self.assertRaises(FileExistsError):
            a.put_overrides(self.drafts,self.root)
        self.assertEqual(p.read_bytes(),b"other")
        self.assertEqual(list(self.root.rglob(a.NAME)),[p])

    def test_recovery_refuses_drift(self):
        a.put_overrides(self.drafts,self.root)
        p=self.root/"act-schedule.service.d"/a.NAME
        p.write_bytes(b"drift")
        with self.assertRaises(RuntimeError):
            a.remove_overrides(self.drafts,self.root)
        self.assertEqual(len(list(self.root.rglob(a.NAME))),4)

    def test_cache_rules(self):
        self.assertEqual(a.cache_directives("/old","/new","/old/.next/cache /run/shared"),
                         "ReadWritePaths=\nReadWritePaths=/new/.next/cache /run/shared\n")
        for value in ("/other", "/old/.next/cache /old/.next", "/old/.next/cache /old/.next/cache"):
            with self.assertRaises(RuntimeError):
                a.cache_directives("/old","/new",value)

    def test_rollback_after_failed_health(self):
        helper=Mock()
        helper.start.side_effect=[RuntimeError("health"),None]
        with patch.object(a,"put_overrides",side_effect=lambda d:a.__dict__["original_put"](d,self.root)), \
             patch.object(a,"remove_overrides",side_effect=lambda d:a.__dict__["original_remove"](d,self.root)):
            with self.assertRaises(RuntimeError):
                a.switch(helper,None,None,self.old,self.new,self.drafts,(1,2,3))
        self.assertFalse(list(self.root.rglob(a.NAME)))
        self.assertEqual(helper.start.call_args.args[0],self.old)

    def test_wrong_host_stops(self):
        with patch.object(a.socket,"gethostname",return_value="wrong"),patch.object(a.sys,"argv",["activate.py","--activate"]),patch.object(a,"helpers") as helpers:
            with self.assertRaises(RuntimeError):
                a.main()
            helpers.assert_not_called()


a.original_put=a.put_overrides
a.original_remove=a.remove_overrides
