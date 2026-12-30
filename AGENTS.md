# AI Agent Engineering Playbook & Repository Guide

> **Target Audience**: Autonomous AI coding agents and human engineers working on **Sovereign Mini Datacenter** ([sovereign-mini-datacenter](https://github.com/iliachry/sovereign-mini-datacenter)).  
> **Author & Lead Architect**: [Ilias Chrysovergis](https://iliachry.com) · [Metatopia Studio](https://metatopia.gr) · License: MIT · © 2026  
> **Deep Reference**: Full directory tree & per-module subsystem contracts live in [`docs/AGENT_RUNBOOK.md`](docs/AGENT_RUNBOOK.md) and [`docs/FEATURE_CATALOG.md`](docs/FEATURE_CATALOG.md).

---

## 1. Repository Purpose & Architecture

**Sovereign Mini Datacenter** is an open-source, solar-backed micro-datacenter stack with air-cooled AI nodes and a liquid-cooled host:

1. **Cloud Independence & Off-Grid Capability**: Operates without relying on centralized cloud providers. Reference 8-panel build (3,280 W) yields ~14.5 kWh/day annual average against 11.2 kWh/day at 12 h/day GPU duty cycle.
2. **Local AI & Multi-Agent Copilots**: On-premise Ollama LLM inference + Qdrant vector search (`knowledge_indexer.py`, `gitlab_reviewer.py`, `sentinel_copilot.py`).
3. **Multi-Spectral Failover & Space DTN**: 10GbE fiber $\to$ Starlink/5G $\to$ Sub-GHz LoRa Meshtastic $\to$ RFC 9171 Space DTN (`dtn/bundle.py`, `dtn/router.py`).
4. **Tiered Load Shedding (software state, no hardware actuation)**: Battery SoC maps to level 0–4 (50 / 30 / 20 / 10 %); `EnterpriseManager` pauses tracked apps by power tier.
5. **Post-Quantum Cryptography**: ML-DSA-65/87 (FIPS 204 algorithm) for node wallets and `.smdc-app` packages, and ML-KEM-768/1024 (FIPS 203 algorithm) as a library + self-test.

---

## 2. Core Layout & Contract Invariants

- **`src/sovereign_dc/`**: Core library & `smdc` CLI (`config.py`, `events.py`, `cli.py`, `hal/`, `security/pqc.py`, `web/dashboard.py`, `mesh/`, `agents/`, `space/`, `economy/`, `mcp/`, `enterprise/`, `metaverse/`).
- **`docs/`**: WebGL 3D Digital Twin (`index.html`, `js/`, `css/`), `FEATURE_CATALOG.md` (`FEAT-01`..`FEAT-10`), `AGENT_RUNBOOK.md`.
- **`software/`**: Docker Compose overlays + byte-identical standalone mirrors verified by `bash scripts/check_mirrors.sh` and `bash scripts/validate_compose.sh`.
- **`firmware/` & `terraform/`**: ESP32 VE.Direct + DS18B20 bridge (`tests/firmware/run.sh`) and OpenTofu/Terraform modules (`terraform/`).

### Critical Subsystem Contracts
- **Load-Shedding Policy (`SHEDDING_L1_SOC`..`SHEDDING_L4_SOC`, `SHEDDING_HYSTERESIS_SOC`)**: Validated together (`L1 > L2 > L3 > L4` in `0–100`); if any threshold is invalid, one warning is logged and **all four defaults** (50 / 30 / 20 / 10 %) are used.
- **HAL Boundaries (`hal/`)**: `gpu.py` reads GPU name & total memory via `nvidia-smi` (unified memory on Tegra/GB10); `storage.py` uses `shutil.disk_usage`; `power.py` & `thermal.py` scrape `power_exporter.py` `/metrics`.
- **Dashboard & Control Plane (`web/dashboard.py`)**: Binds `127.0.0.1` by default. `SMDC_DASHBOARD_TOKEN` protects non-local reads/SSE (`?token=` on `/api/telemetry/stream`) and all control POSTs; `SMDC_DASHBOARD_ALLOWED_HOSTS` governs `Host` header validation; `SMDC_CORS_ORIGIN` (`https://iliachry.com`) controls cross-origin twin access. Missing telemetry outside simulation returns HTTP 503.
- **DTN Bundles (`space/dtn/`)**: `POST /api/control/dtn-transmit`, MCP `spool_dtn_bundle`, and `SMDCClient.send_dtn_bundle` accept `destination`, `payload`/`payload_b64`, `ttl` (seconds, default 7 days, capped at 30 days), `priority` (`0..3`), `source`. `PQCSigner.sign_bundle` / `verify_bundle` exist in `security/pqc.py`, but nothing in the DTN bundle/router path calls them.
- **Economy (`economy/`)**: One shared wallet/ledger in `get_state_dir()` (`SMDC_STATE_DIR` or `~/.smdc`); unidirectional off-chain micropayment state channels. **Dynamic Solar-Aware Pricing Engine (`market.py`)**: multiplies catalog rates by an energy factor — a 50% discount while solar harvest is at least 500 W and battery SoC at least 75%, nominal pricing down to 40% SoC, a 1.5x surge below 40% SoC and a 3.0x surge below 25% SoC.
- **GUI Feature Catalog & Verification**: Every GUI control/view maps to `docs/FEATURE_CATALOG.md` (`FEAT-01`..`FEAT-10`), verified by `tests/test_feature_catalog_parity.py` and `scripts/audit_ui_and_walkthrough.py`.

---

## 3. Coding Standards & Quality Gates

- **Python $\ge 3.11$** with explicit type annotations, lazy `%s` logging (never `logging.basicConfig` at import time), and `ruff` + `mypy` compliance.
- **Mermaid & Math**: Quote Mermaid labels with special chars/spaces (`NodeID["Label"]`), no bare `|` in labels, no raw `<` / `>` in unquoted edges; display math `$$` on separate lines; no `_` inside `\text{...}`.
- **Quality Gates (Run Before Every Commit)**:
  ```bash
  bash scripts/quality_gate.sh        # Ruff format + lint, Mypy (62 files), Pytest (1509 tests, 92.9% coverage), mirror & compose checks
  bash tests/firmware/run.sh          # ESP32 Arduino + ESPHome host harness (52 tests)
  uv run smdc --help && uv run smdc doctor
  ```
- **Pre-Commit Checklist**:
  1. All quality gates & tests pass (`1509` collected, `92.9% coverage`, `0` failures).
  2. `GWI` audit passes (`kb gwi audit . --strict --strict-lenses`, `G >= 9.00`).
  3. Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`), synced docs, and green GitHub/GitLab CI after push.
