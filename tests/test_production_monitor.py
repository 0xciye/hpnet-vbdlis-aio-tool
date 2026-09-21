from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_monitor_covers_required_production_signals_without_embedded_secrets():
    script = (ROOT / "server/ops/monitor.sh").read_text(encoding="utf-8")
    for signal in ("api db caddy backup", "/backups/daily/*.dump", "/health",
                   "openssl x509 -checkend", "df -P /", "HPNET_MONITOR_WEBHOOK_URL"):
        assert signal in script
    assert "password=" not in script.casefold()
    assert "token=" not in script.casefold()


def test_monitor_timer_is_bounded_and_uses_protected_service():
    service = (ROOT / "server/ops/systemd/hpnet-monitor.service").read_text(encoding="utf-8")
    timer = (ROOT / "server/ops/systemd/hpnet-monitor.timer").read_text(encoding="utf-8")
    assert "NoNewPrivileges=true" in service
    assert "ProtectSystem=strict" in service
    assert "OnUnitActiveSec=5min" in timer
    assert "Persistent=true" in timer
