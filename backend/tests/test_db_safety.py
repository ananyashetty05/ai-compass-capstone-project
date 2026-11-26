from tests import db_safety

PROTECTED = {db_safety.target("postgresql://u:p@ep-main-pooler.example.invalid/neondb"): "DATABASE_URL",
             db_safety.target("postgresql://u:p@ep-dev.example.invalid/neondb"): "REGISTRY_DEV_DATABASE_URL"}


def test_protected_databases_are_refused_whatever_the_host_form_or_credentials():
    assert "DATABASE_URL" in db_safety.violation("postgres://x:y@EP-MAIN.example.invalid:5432/neondb?sslmode=require", PROTECTED)
    assert "REGISTRY_DEV_DATABASE_URL" in db_safety.violation("postgresql://x:y@ep-dev-pooler.example.invalid/neondb", PROTECTED)
    assert db_safety.violation("dbname=neondb", PROTECTED)
    assert db_safety.violation("postgresql://x:y@ep-disposable.example.invalid/neondb", PROTECTED) is None


def test_env_file_and_environment_are_both_protected(tmp_path):
    f = tmp_path / ".env"
    f.write_text("DATABASE_URL=postgresql://u:p@a.example.invalid/db\n")
    got = db_safety.protected_targets(f, {"REGISTRY_DEV_DATABASE_URL": "postgresql://u:p@b.example.invalid/db"})
    assert set(got.values()) == {"DATABASE_URL", "REGISTRY_DEV_DATABASE_URL"}
