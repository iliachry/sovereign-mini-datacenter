# Sovereign Mini Datacenter — Master Feature Catalog

> **Purpose**: Canonical feature inventory (`FEAT-01`..`FEAT-10`) mapped to implementation modules and executable verification specs in `tests/test_feature_catalog_parity.py`.

| Feature ID | Subsystem | Implementation | Verification Spec |
| :--- | :--- | :--- | :--- |
| `FEAT-01` | Solar, BMS & Thermal Prometheus Exporter + ESP32 Bridge Reader | `src/sovereign_dc/telemetry.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-02` | Tiered Battery Load-Shedding Policy & Sentinel Mode Publisher | `src/sovereign_dc/config.py`, `src/sovereign_dc/agents/sentinel_copilot.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-03` | RFC 9171 BPv7 Space DTN Store-and-Forward Spool & Circular-Orbit Pass Predictor | `src/sovereign_dc/space/dtn/`, `src/sovereign_dc/space/orbital/` | `tests/test_feature_catalog_parity.py` |
| `FEAT-04` | NIST FIPS 203/204 Post-Quantum Cryptography Wallets & Package Signatures | `src/sovereign_dc/security/pqc.py`, `src/sovereign_dc/economy/wallet.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-05` | Append-Only Compute Credit Ledger, Micro-Payment State Channels & Solar Price Oracle | `src/sovereign_dc/economy/ledger.py`, `src/sovereign_dc/economy/market.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-06` | Enterprise Workload Manifest (`smdc-app.yaml`), Registry & Trusted-Key Verification | `src/sovereign_dc/enterprise/`, `src/sovereign_dc/cli.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-07` | Real-Time Operations Web Dashboard, Digital Shadow SSE & DNS-Rebinding Guard | `src/sovereign_dc/web/dashboard.py` | `tests/test_feature_catalog_parity.py` |
| `FEAT-08` | Native JSON-RPC 2.0 Model Context Protocol (MCP) Server | `src/sovereign_dc/mcp/` | `tests/test_feature_catalog_parity.py` |
| `FEAT-09` | 5G RAN Slicing, 3GPP UMi Ray-Tracer, SA-PPO UAV Agent & DePIN SLA Consensus | `src/sovereign_dc/metaverse/` | `tests/test_feature_catalog_parity.py` |
| `FEAT-10` | Three.js WebGL 3D Digital Twin, Off-Grid Sizing Configurator & 3-Year TCO Simulator | `docs/index.html`, `docs/js/` | `tests/test_feature_catalog_parity.py` |
