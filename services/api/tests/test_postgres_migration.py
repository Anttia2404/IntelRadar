import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
MIGRATION = PROJECT_ROOT / "services" / "api" / "migrations" / "0001_initial.sql"


class PostgreSQLMigrationContractTests(unittest.TestCase):
    def test_initial_migration_declares_source_news_uniqueness_and_timezone_types(self):
        sql = MIGRATION.read_text(encoding="utf-8").lower()
        self.assertIn("create table sources", sql)
        self.assertIn("create table news_items", sql)
        self.assertIn("canonical_url text not null unique", sql)
        self.assertIn("published_at timestamptz", sql)
        self.assertIn("collected_at timestamptz not null", sql)
        self.assertIn("references sources(id)", sql)
        self.assertNotIn("create extension vector", sql)
        self.assertIn("pgvector is intentionally absent", sql)


if __name__ == "__main__":
    unittest.main()
