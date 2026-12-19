import tempfile
import time
import unittest
from pathlib import Path
from permission_manager import PermissionManager
import file_manager as files


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.manager = PermissionManager(self.root / "workspace", ttl=1)

    def tearDown(self):
        self.tmp.cleanup()

    def test_categories(self):
        self.assertEqual(self.manager.check_operation("read"), "SAFE")
        self.assertEqual(self.manager.check_operation("delete"), "CONFIRMATION_REQUIRED")
        for operation in ("delete_drive", "format_disk", "delete_windows", "disable_security", "arbitrary_command"):
            with self.assertRaises(PermissionError):
                self.manager.check_operation(operation)

    def test_workspace_resolution_and_blocked_paths(self):
        self.assertEqual(self.manager.validate_path("a/new.txt"), self.manager.workspace / "a/new.txt")
        for target in ("../escape", "a/../../escape", r"..\escape", r"C:\Windows", r"C:foo",
                       "file.txt:stream", ".git/config", ".env", "NUL.txt", "folder."):
            with self.subTest(target=target), self.assertRaises(PermissionError):
                self.manager.validate_path(target)
        with self.assertRaises(PermissionError):
            self.manager.validate_path(self.root / "outside")
        with self.assertRaises(PermissionError):
            files.delete(".", manager=self.manager)

    def test_symlink_and_hardlink(self):
        outside = self.root / "outside"
        outside.mkdir()
        secret = outside / "secret.txt"
        secret.write_text("private")
        link = self.manager.workspace / "link"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation unavailable")
        with self.assertRaises(PermissionError):
            self.manager.validate_path("link/secret.txt")
        import os
        hardlink = self.manager.workspace / "hardlink.txt"
        os.link(secret, hardlink)
        with self.assertRaises(PermissionError):
            self.manager.validate_path(hardlink)

    def test_single_use_exact_operation(self):
        p = self.manager
        request = files.write_files("test.txt", "hello", manager=p)
        self.assertTrue(request["ok"])
        pending = files.delete("test.txt", manager=p)
        cid = pending["confirmation_id"]
        self.assertTrue((p.workspace / "test.txt").exists())
        # Forged approval never deletes.
        with self.assertRaises(PermissionError):
            files.delete("test.txt", manager=p, confirmation_id=cid)
        p.approve(cid)
        result = files.delete("test.txt", manager=p, confirmation_id=cid)
        self.assertTrue(result["ok"])
        self.assertFalse((p.workspace / "test.txt").exists())
        with self.assertRaises(PermissionError):
            p.approve(cid)

    def test_overwrite_append_and_expiration(self):
        p = self.manager
        self.assertTrue(files.create_files("nested dir/empty.py", manager=p)["ok"])
        self.assertEqual((p.workspace / "nested dir/empty.py").read_bytes(), b"")
        self.assertTrue(files.create_files("nested dir/hello world.py", "print('Hello')\n", manager=p)["ok"])
        self.assertEqual(files.read_files("nested dir/hello world.py", manager=p)["content"], "print('Hello')\n")
        self.assertFalse(files.create_files("nested dir/hello world.py", "overwrite", manager=p)["ok"])
        self.assertEqual(files.write_files("nested dir/empty.py", "existing empty", manager=p)["status"], "confirmation_required")
        files.write_files("note.txt", "original", manager=p)
        pending = files.write_files("note.txt", "new", manager=p)
        cid = pending["confirmation_id"]
        p.approve(cid)
        with self.assertRaises(PermissionError):
            files.write_files("note.txt", "different", manager=p, confirmation_id=cid)
        self.assertEqual((p.workspace / "note.txt").read_text(), "original")
        pending = files.append_files("note.txt", " appended", manager=p)
        cid = pending["confirmation_id"]
        p.approve(cid)
        self.assertTrue(files.append_files("note.txt", " appended", manager=p, confirmation_id=cid)["ok"])
        self.assertEqual((p.workspace / "note.txt").read_text(), "original appended")
        pending = files.delete("note.txt", manager=p)
        time.sleep(1.05)
        with self.assertRaises(PermissionError):
            p.approve(pending["confirmation_id"])

    def test_changed_target_refused(self):
        p = self.manager
        files.write_files("note.txt", "original", manager=p)
        pending = files.delete("note.txt", manager=p)
        (p.workspace / "note.txt").write_text("changed content")
        p.approve(pending["confirmation_id"])
        with self.assertRaises(PermissionError):
            files.delete("note.txt", manager=p, confirmation_id=pending["confirmation_id"])
        self.assertTrue((p.workspace / "note.txt").exists())


if __name__ == "__main__":
    unittest.main()
