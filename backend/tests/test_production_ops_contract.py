from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_backup_script_forces_owner_only_permissions() -> None:
    source = (ROOT / "scripts" / "backup_postgres.sh").read_text(encoding="utf-8")
    assert "umask 077" in source
    assert 'mkdir -m 700 -- "$backup_dir"' in source
    assert 'stat -c %a "$backup_dir"' in source
    assert 'chmod 600 "$pending/archive.sql.gz" "$pending/archive.sha256"' in source


def test_linux_shell_entrypoints_use_lf_line_endings() -> None:
    scripts = [
        *(ROOT / "deploy" / "aliyun").glob("*.sh"),
        *(ROOT / "scripts").glob("*.sh"),
    ]
    assert scripts
    for path in scripts:
        assert b"\r" not in path.read_bytes(), f"{path.relative_to(ROOT)} must use LF for Linux shebangs"


def test_cloud_shortcuts_stop_before_any_work() -> None:
    folder = ROOT / "deploy" / "aliyun"
    for name in ("deploy.sh", "update.sh"):
        lines = (folder / name).read_text(encoding="utf-8").splitlines()
        commands = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
        assert len(commands) == 2
        assert commands[0].startswith("echo '") and "OPERATIONS.md" in commands[0]
        assert commands[1] == "exit 2"
    lines = (folder / "cron.example").read_text(encoding="utf-8").splitlines()
    assert all(not line.strip() or line.startswith("#") for line in lines)


def test_display_composition_has_no_backup_mount_or_writer() -> None:
    import yaml

    for filename in ("docker-compose.yml", "deploy/compose.production.v101.yml",
                     "deploy/compose.workspace.yml", "deploy/compose.display-only.yml"):
        data = yaml.safe_load((ROOT / filename).read_text(encoding="utf-8"))
        assert "backups" not in (data.get("volumes") or {})
        for service in data["services"].values():
            assert "BACKUP_DIR" not in (service.get("environment") or {})
            assert all("backup" not in str(mount).lower() for mount in service.get("volumes", []))
    assert "/app/backups" not in (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")


def test_cloud_guide_only_allows_local_backup_and_image_build() -> None:
    guide = (ROOT / "docs/guides/ALIYUN_DEPLOYMENT.md").read_text(encoding="utf-8")
    assert "仅在本机" in guide and "OPERATIONS.md" in guide
    for stale in ("./scripts/backup_postgres.sh", "OSS 私有", "docker compose build",
                  "sudo bash deploy/aliyun/deploy.sh", "sudo bash deploy/aliyun/update.sh"):
        assert stale not in guide


def test_standard_production_example_does_not_enable_uninstalled_ocr_extra() -> None:
    source = (ROOT / "deploy" / ".env.production.example").read_text(encoding="utf-8")
    assert "OCR_MODE=disabled" in source
    assert "OCR_MODE=local_paddle" not in source


def test_provider_smoke_uses_application_quote_timestamp_qualification() -> None:
    source = (ROOT / "scripts" / "provider_smoke.py").read_text(encoding="utf-8")
    assert "MarketService._qualify_quote_timestamp" in source
    assert '"verified_realtime"' in source
    assert '"provider_realtime"' in source


def test_production_dockerfile_installs_the_wheel_built_from_current_source() -> None:
    source = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert '"china-fund-decision[market]"' in source
    assert "china-fund-decision[market]==" not in source
    assert "--no-index --find-links=/wheels" in source


def test_frontend_builder_caps_node_heap_for_small_production_hosts() -> None:
    source = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "ENV NODE_OPTIONS=--max-old-space-size=512" in source
    assert "ENV CARGO_BUILD_JOBS=1" in source
