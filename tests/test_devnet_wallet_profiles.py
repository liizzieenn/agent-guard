from solders.keypair import Keypair
import pytest

from ui import auth, devnet_wallets


def test_wallet_link_uses_only_public_key_and_is_per_account(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_GUARD_DB", str(tmp_path / "wallets.db"))
    owner = auth.register("ტესტი", "wallet-owner@example.ge", "Local-Devnet-123")
    other = auth.register("ტესტი", "wallet-other@example.ge", "Local-Devnet-123")
    key = str(Keypair().pubkey())
    with pytest.raises(ValueError):
        devnet_wallets.link(owner.id, "0000 not a public key")
    devnet_wallets.link(owner.id, key)
    assert devnet_wallets.address_for_user(owner.id) == key
    assert devnet_wallets.address_for_user(other.id) is None
    devnet_wallets.unlink(owner.id)
    assert devnet_wallets.address_for_user(owner.id) is None
