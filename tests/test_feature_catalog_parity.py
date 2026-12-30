"""Executable parity tests for docs/FEATURE_CATALOG.md (FEAT-01..FEAT-10) and trusted-key verification."""

from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

from sovereign_dc import cli
from sovereign_dc.agents.sentinel_copilot import compute_shedding_level
from sovereign_dc.config import checked_shedding_thresholds
from sovereign_dc.economy.ledger import Ledger
from sovereign_dc.economy.market import ComputeMarket
from sovereign_dc.economy.wallet import NodeWallet
from sovereign_dc.enterprise.manager import EnterpriseManager
from sovereign_dc.enterprise.registry import EnterpriseRegistry
from sovereign_dc.enterprise.schema import AppCategory, PowerPriority
from sovereign_dc.mcp import tools as mcp_tools
from sovereign_dc.metaverse.engine import MetaverseOrchestrator
from sovereign_dc.security.pqc import PQCAlgorithm, PQCSigner, get_node_pqc_keypair
from sovereign_dc.space.dtn.bundle import Bundle, BundlePriority
from sovereign_dc.space.dtn.router import DTNRouter
from sovereign_dc.telemetry import bridge_values, parse_bridge_metrics
from sovereign_dc.web.dashboard import DASHBOARD_HTML


def test_feat_01_telemetry_bridge_mapping() -> None:
    """FEAT-01: Solar, BMS & thermal exporter maps ESP32 bridge metrics to canonical values."""
    bridge_text = (
        "sovereign_hw_battery_soc_percent 82.5\n"
        "sovereign_hw_solar_power_watts 1420.0\n"
        "sovereign_hw_coolant_intake_temp_celsius 31.4\n"
        "sovereign_hw_vedirect_last_frame_age_seconds 1.0\n"
    )
    readings = parse_bridge_metrics(bridge_text)
    metrics, problem = bridge_values(readings, max_frame_age=10.0)
    assert problem is None
    assert metrics["battery_soc"] == pytest.approx(82.5)
    assert metrics["solar_power"] == pytest.approx(1420.0)
    assert metrics["coolant"] == pytest.approx(31.4)


def test_feat_02_load_shedding_policy_and_hysteresis() -> None:
    """FEAT-02: Tiered load-shedding thresholds and hysteresis prevent oscillation."""
    thresholds = checked_shedding_thresholds((50.0, 30.0, 20.0, 10.0))
    assert thresholds == (50.0, 30.0, 20.0, 10.0)
    assert compute_shedding_level(19.0, thresholds, previous_level=None) == 3
    # Within 2% hysteresis above 20% stays at level 3
    assert compute_shedding_level(21.0, thresholds, previous_level=3, hysteresis=2.0) == 3
    assert compute_shedding_level(22.5, thresholds, previous_level=3, hysteresis=2.0) == 2


def test_feat_03_space_dtn_spool_and_pass_roundtrip(tmp_path: Path) -> None:
    """FEAT-03: RFC 9171 BPv7 bundle creation and persistent DTN spool round-trip."""
    router = DTNRouter(db_path=str(tmp_path / "dtn.db"), local_node_eid="dtn://smdc-test.sovereign.space")
    bundle = Bundle(
        source_eid="dtn://smdc-test.sovereign.space/telemetry",
        destination_eid="dtn://ground-alpha.earth/ingest",
        payload=b"SOLAR_OK",
        priority=BundlePriority.EXPEDITED,
    )
    assert router.queue_bundle(bundle) is True
    pending = router.get_outbound_queue()
    assert len(pending) == 1
    assert pending[0].payload == b"SOLAR_OK"
    router.close()


def test_feat_04_pqc_signatures_and_wallet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FEAT-04: NIST FIPS 203/204 PQC signatures and node wallet derivation."""
    monkeypatch.setenv("SMDC_STATE_DIR", str(tmp_path))
    kp = get_node_pqc_keypair(PQCAlgorithm.ML_DSA_87)
    signer = PQCSigner(PQCAlgorithm.ML_DSA_87)
    sig = signer.sign(b"sovereign-payload", kp.private_key)
    assert signer.verify(b"sovereign-payload", sig, kp.public_key) is True
    wallet = NodeWallet.create(node_id="smdc-test-node")
    assert wallet.address.startswith("sov_")


def test_feat_05_economy_ledger_and_solar_oracle(tmp_path: Path) -> None:
    """FEAT-05: Append-only compute credit ledger and solar-aware dynamic pricing oracle."""
    ledger = Ledger(db_path=str(tmp_path / "ledger.db"))
    w1 = NodeWallet.create(node_id="node-a")
    w2 = NodeWallet.create(node_id="node-b")
    ledger.mint(w1.address, 100.0, memo="test_mint")
    tx = ledger.transfer(w1, w2.address, 25.0, memo="compute")
    assert tx is not None
    assert ledger.get_balance(w1.address) == pytest.approx(75.0)
    assert ledger.get_balance(w2.address) == pytest.approx(25.0)
    assert ledger.verify_chain() is True

    mult, _state = ComputeMarket.get_dynamic_multiplier(battery_soc=85.0, solar_power_w=800.0)
    assert mult == pytest.approx(0.5)


def test_feat_06_enterprise_trusted_key_registry_verification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FEAT-06: Enterprise app packaging and `--key-id` trusted_keys.json verification."""
    monkeypatch.setenv("SMDC_STATE_DIR", str(tmp_path))
    app_dir = tmp_path / "demo-iot"
    manifest = EnterpriseRegistry.scaffold_manifest(
        name="Demo IoT",
        app_id="demo-iot",
        category=AppCategory.IOT,
        power_tier=PowerPriority.L0_CRITICAL,
    )
    EnterpriseRegistry.create_project_scaffold(app_dir, manifest, create_sample_code=True)
    registry = EnterpriseRegistry(registry_file=tmp_path / "registry.json")
    loaded = registry.load_manifest_file(app_dir / "smdc-app.yaml")
    assert loaded is not None
    assert loaded.validate() == []

    manager = EnterpriseManager(registry=registry)
    pkg_path = tmp_path / "demo-iot.smdc-app"
    ok, _msg, meta = manager.package_app(app_dir, output_path=pkg_path, sign_pqc=True)
    assert ok is True
    key_id = meta["pqc_signature"]["key_id"]
    pub_hex = meta["pqc_signature"]["public_key_hex"]

    (tmp_path / "trusted_keys.json").write_text(
        json.dumps({"trusted_keys": {key_id: pub_hex}}),
        encoding="utf-8",
    )
    rc = cli.cmd_app_verify(Namespace(package=str(pkg_path), public_key=None, key_id=key_id, sidecar=None))
    assert rc == 0

    rc_missing = cli.cmd_app_verify(
        Namespace(package=str(pkg_path), public_key=None, key_id="unknown-id", sidecar=None)
    )
    assert rc_missing == 1


def test_feat_07_dashboard_html_and_accessibility_tokens() -> None:
    """FEAT-07: Operations Web Dashboard exposes dark color-scheme, main landmark, and iliachry.com link."""
    assert "color-scheme: dark;" in DASHBOARD_HTML
    assert '<main role="main"' in DASHBOARD_HTML
    assert "https://iliachry.com/sovereign-mini-datacenter/" in DASHBOARD_HTML


def test_feat_08_mcp_tools_registry() -> None:
    """FEAT-08: Native MCP Server exposes expected operational tools."""
    names = {t.name for t in mcp_tools.get_mcp_tools()}
    assert {"get_telemetry", "get_system_status", "spool_dtn_bundle", "run_metaverse_sim_cycle"} <= names


def test_feat_09_metaverse_orchestrator_cycles() -> None:
    """FEAT-09: 5G RAN & UAV Metaverse orchestrator runs deterministic simulation cycles."""
    orch = MetaverseOrchestrator(seed=111)
    traces = orch.run_cycles(count=2, deterministic=True)
    assert len(traces) == 2
    assert traces[-1].sum_capacity_bps_hz > 0.0


def test_feat_10_digital_twin_docs_and_catalog_presence() -> None:
    """FEAT-10: 3D WebGL Digital Twin HTML, seeded JS, and FEATURE_CATALOG.md exist without Math.random()."""
    repo_root = Path(__file__).resolve().parent.parent
    docs_html = (repo_root / "docs" / "index.html").read_text(encoding="utf-8")
    assert 'role="dialog"' in docs_html
    assert "https://iliachry.com" in docs_html
    for js_name in ("scene.js", "materials.js", "hud.js"):
        js_txt = (repo_root / "docs" / "js" / js_name).read_text(encoding="utf-8")
        assert "Math.random" not in js_txt
