"""Database backups keep research safe across code updates."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import cli
import store


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        patcher = patch.object(store, "DB", self.folder / "aligntrace.sqlite3")
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_row(self, value):
        with closing(sqlite3.connect(store.DB)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS notes (text TEXT)")
            db.execute("INSERT INTO notes VALUES (?)", (value,))

    def test_backup_copies_the_database_into_a_backups_folder(self):
        self.write_row("Port of Tyne research")
        target = store.backup()
        self.assertEqual(target.parent, self.folder / "backups")
        with closing(sqlite3.connect(target)) as copy:
            self.assertEqual(copy.execute("SELECT text FROM notes").fetchall(), [("Port of Tyne research",)])

    def test_only_the_newest_copies_are_kept(self):
        self.write_row("x")
        copies = [store.backup(keep=2) for _ in range(4)]
        remaining = sorted((self.folder / "backups").iterdir())
        self.assertEqual(remaining, sorted(copies[-2:]))

    def test_no_database_means_nothing_to_back_up(self):
        self.assertIsNone(store.backup())
        self.assertFalse((self.folder / "backups").exists())

    def test_backup_command(self):
        self.write_row("x")
        self.assertEqual(cli.main(None, ["backup"]), 0)
        self.assertEqual(len(list((self.folder / "backups").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
