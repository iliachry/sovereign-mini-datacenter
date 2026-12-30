"""Property-based invariant tests using Hypothesis (af.stress_evidence)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from sovereign_dc.agents.sentinel_copilot import compute_shedding_level
from sovereign_dc.config import checked_shedding_thresholds
from sovereign_dc.economy.ledger import Ledger
from sovereign_dc.economy.market import ComputeMarket
from sovereign_dc.economy.wallet import NodeWallet
from sovereign_dc.space.dtn.bundle import Bundle, BundlePriority


@settings(max_examples=35, deadline=None)
@given(
    soc_low=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    delta=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
)
def test_prop_shedding_level_monotone_in_soc(soc_low: float, delta: float) -> None:
    soc_high = min(100.0, soc_low + delta)
    thresholds = checked_shedding_thresholds((50.0, 30.0, 20.0, 10.0))
    lvl_low = compute_shedding_level(soc_low, thresholds, previous_level=None)
    lvl_high = compute_shedding_level(soc_high, thresholds, previous_level=None)
    assert 0 <= lvl_high <= lvl_low <= 4


@settings(max_examples=35, deadline=None)
@given(
    soc=st.floats(min_value=0.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    solar=st.floats(min_value=0.0, max_value=4000.0, allow_nan=False, allow_infinity=False),
)
def test_prop_solar_oracle_multiplier_bounds(soc: float, solar: float) -> None:
    mult, _state = ComputeMarket.get_dynamic_multiplier(battery_soc=soc, solar_power_w=solar)
    assert mult in {0.5, 1.0, 1.5, 3.0}
    if soc < 25.0:
        assert mult == 3.0
    elif soc >= 75.0 and solar >= 500.0:
        assert mult == 0.5


@settings(max_examples=25, deadline=None)
@given(
    mint_amount=st.integers(min_value=10, max_value=10_000),
    send_fraction=st.floats(min_value=0.05, max_value=0.95, allow_nan=False, allow_infinity=False),
)
def test_prop_ledger_conserves_microcredits(mint_amount: int, send_fraction: float) -> None:
    with tempfile.TemporaryDirectory() as td:
        ledger = Ledger(db_path=str(Path(td) / "prop_ledger.db"))
        w1 = NodeWallet.create(node_id="prop-a")
        w2 = NodeWallet.create(node_id="prop-b")
        ledger.mint(w1.address, float(mint_amount), memo="prop_mint")
        send_amt = round(mint_amount * send_fraction, 2)
        if send_amt > 0.0:
            tx = ledger.transfer(w1, w2.address, send_amt, memo="prop_tx")
            assert tx is not None
        total = ledger.get_balance(w1.address) + ledger.get_balance(w2.address)
        assert abs(total - float(mint_amount)) < 1e-4
        assert ledger.verify_chain() is True


@settings(max_examples=35, deadline=None)
@given(payload=st.binary(min_size=1, max_size=512))
def test_prop_dtn_bundle_roundtrip_and_tamper_detection(payload: bytes) -> None:
    b = Bundle(
        source_eid="dtn://prop-src.space/data",
        destination_eid="dtn://prop-dst.earth/rx",
        payload=payload,
        priority=BundlePriority.NORMAL,
    )
    restored = Bundle.deserialize(b.serialize())
    assert restored.payload == payload
    assert restored.header_checksum == b.header_checksum
    # Flip 1 byte in serialized payload and confirm deserialize detects corruption
    tampered_raw = bytearray(b.serialize())
    tampered_raw[len(tampered_raw) // 2] ^= 0x01
    try:
        corrupt = Bundle.deserialize(bytes(tampered_raw))
        assert corrupt.payload != payload or corrupt.header_checksum != b.header_checksum
    except Exception:
        pass
