import json
import os

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi.testclient import TestClient

import crypto_box
from app import Settings, create_app
from storage import Storage


class FakeChain:
    def __init__(self):
        self.owners, self.uris, self.hashes = {}, {}, {}

    def mint(self, token_id, owner, uri, phash):
        self.owners[token_id], self.uris[token_id], self.hashes[phash] = owner, uri, token_id

    def owner_of(self, token_id):
        if token_id not in self.owners:
            raise ValueError("nonexistent")
        return self.owners[token_id]

    def token_uri(self, token_id):
        return self.uris[token_id]

    def token_by_hash(self, phash):
        return self.hashes.get(phash, 0)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", crypto_box.new_master_key())
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("DEPLOYMENT_FILE", str(tmp_path / "none.json"))
    settings = Settings()
    chain = FakeChain()
    store = Storage(settings.storage_dir, settings.public_base_url)
    client = TestClient(create_app(settings, chain, store))
    return client, chain


ALICE, BOB = Account.create(), Account.create()
PROMPT = "You are a senior equity analyst.   Summarize the 10-K risk factors in 5 bullets."
BODY = dict(title="10-K risk summarizer", description="Summarizes 10-K risk factors clearly.",
            model="Claude", category="Finance", sample_output="1. Supply chain...", prompt=PROMPT)


def prepare_and_mint(client, chain, owner=ALICE, token_id=1):
    r = client.post("/api/prepare", json={**BODY, "creator": owner.address})
    assert r.status_code == 200, r.text
    data = r.json()
    chain.mint(token_id, owner.address, data["tokenURI"], data["promptHash"])
    return data


def sign_unlock(client, acct, token_id=1):
    msg = client.get("/api/nonce", params={"token_id": token_id, "address": acct.address}).json()["message"]
    sig = Account.sign_message(encode_defunct(text=msg), acct.key).signature.hex()
    return client.post("/api/unlock", json={"token_id": token_id, "address": acct.address, "signature": sig})


def test_metadata_is_public_but_prompt_is_encrypted(env):
    client, chain = env
    data = prepare_and_mint(client, chain)
    meta = client.get(data["tokenURI"].replace("http://127.0.0.1:8000", "")).json()
    assert meta["name"] == "10-K risk summarizer"
    assert "Summarize the 10-K" not in json.dumps(meta)
    assert data["promptHash"] == crypto_box.prompt_hash(PROMPT)


def test_owner_can_unlock(env):
    client, chain = env
    prepare_and_mint(client, chain)
    r = sign_unlock(client, ALICE)
    assert r.status_code == 200
    assert r.json()["prompt"] == crypto_box.normalize_prompt(PROMPT)


def test_non_owner_cannot_unlock_and_ownership_follows_transfer(env):
    client, chain = env
    prepare_and_mint(client, chain)
    assert sign_unlock(client, BOB).status_code == 403
    chain.owners[1] = BOB.address  # NFT sold to Bob
    assert sign_unlock(client, BOB).status_code == 200
    assert sign_unlock(client, ALICE).status_code == 403


def test_nonce_is_single_use_and_signature_must_match(env):
    client, chain = env
    prepare_and_mint(client, chain)
    msg = client.get("/api/nonce", params={"token_id": 1, "address": ALICE.address}).json()["message"]
    bob_sig = Account.sign_message(encode_defunct(text=msg), BOB.key).signature.hex()
    assert client.post("/api/unlock", json={"token_id": 1, "address": ALICE.address, "signature": bob_sig}).status_code == 401
    # nonce was consumed by the failed attempt, so replaying a valid signature fails too
    good = Account.sign_message(encode_defunct(text=msg), ALICE.key).signature.hex()
    assert client.post("/api/unlock", json={"token_id": 1, "address": ALICE.address, "signature": good}).status_code == 401


def test_duplicate_prompt_rejected_even_with_different_spacing(env):
    client, chain = env
    prepare_and_mint(client, chain)
    r = client.post("/api/prepare", json={**BODY, "prompt": PROMPT.replace("   ", " ") + "  ", "creator": BOB.address})
    assert r.status_code == 409


def test_ciphertext_cannot_be_moved_to_another_token():
    key = crypto_box.load_master_key(crypto_box.new_master_key())
    box = crypto_box.encrypt_prompt("secret prompt text", key, "0xaaa")
    with pytest.raises(Exception):
        crypto_box.decrypt_prompt(box, key, "0xbbb")


def test_storage_refuses_non_ipfs_urls(tmp_path):
    s = Storage(tmp_path, "http://127.0.0.1:8000")
    with pytest.raises(ValueError):
        s.fetch("http://169.254.169.254/latest/meta-data")


# ---------- copy attacks and multiple networks ----------

def test_copied_token_uri_cannot_unlock(env):
    """Attacker mints their own token pointing at someone else's metadata (with a different hash)."""
    client, chain = env
    data = prepare_and_mint(client, chain)
    chain.owners[2], chain.uris[2] = BOB.address, data["tokenURI"]  # copy, original hash still -> token 1
    assert sign_unlock(client, BOB, token_id=2).status_code == 403


@pytest.fixture
def two_nets(tmp_path, monkeypatch):
    monkeypatch.setenv("MASTER_KEY", crypto_box.new_master_key())
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "store"))
    monkeypatch.setenv("NETWORKS", "amoy,baseSepolia")
    settings = Settings()
    deps = {"amoy": (80002, "0x" + "a" * 40), "baseSepolia": (84532, "0x" + "b" * 40)}
    for name, (cid, nft) in deps.items():
        settings.deployment_files[name] = tmp_path / f"{name}.json"
        settings.deployment_files[name].write_text(json.dumps({
            "network": name, "chainId": cid, "promptNFT": nft, "marketplace": nft, "abi": {}}))
    chains = {"amoy": FakeChain(), "baseSepolia": FakeChain()}
    store = Storage(settings.storage_dir, settings.public_base_url)
    return TestClient(create_app(settings, storage=store, chains=chains)), chains


def unlock_on(client, acct, network, token_id=1):
    msg = client.get("/api/nonce", params={"token_id": token_id, "address": acct.address, "network": network}).json()["message"]
    sig = Account.sign_message(encode_defunct(text=msg), acct.key).signature.hex()
    return client.post("/api/unlock", json={"token_id": token_id, "address": acct.address, "signature": sig, "network": network})


def test_config_lists_both_networks_with_default_first(two_nets):
    client, _ = two_nets
    cfg = client.get("/api/config").json()
    assert cfg["defaultNetwork"] == "amoy" and cfg["chainId"] == 80002
    assert [n["network"] for n in cfg["networks"]] == ["amoy", "baseSepolia"]
    assert cfg["networks"][1]["currency"] == "ETH"


def test_mint_and_unlock_on_second_network(two_nets):
    client, chains = two_nets
    r = client.post("/api/prepare", json={**BODY, "creator": ALICE.address, "network": "baseSepolia"})
    assert r.status_code == 200 and r.json()["network"] == "baseSepolia"
    chains["baseSepolia"].mint(1, ALICE.address, r.json()["tokenURI"], r.json()["promptHash"])
    msg = client.get("/api/nonce", params={"token_id": 1, "address": ALICE.address, "network": "baseSepolia"}).json()["message"]
    assert "Chain ID: 84532" in msg
    res = unlock_on(client, ALICE, "baseSepolia")
    assert res.status_code == 200 and res.json()["prompt"] == crypto_box.normalize_prompt(PROMPT)


def test_same_prompt_cannot_be_minted_on_both_networks(two_nets):
    client, chains = two_nets
    r = client.post("/api/prepare", json={**BODY, "creator": ALICE.address, "network": "amoy"})
    chains["amoy"].mint(1, ALICE.address, r.json()["tokenURI"], r.json()["promptHash"])
    r2 = client.post("/api/prepare", json={**BODY, "creator": BOB.address, "network": "baseSepolia"})
    assert r2.status_code == 409 and "amoy" in r2.json()["detail"]


def test_metadata_copied_to_other_network_does_not_decrypt(two_nets):
    """Attacker mints the same URI + hash directly on the other network's contract (bypassing the site)."""
    client, chains = two_nets
    r = client.post("/api/prepare", json={**BODY, "creator": ALICE.address, "network": "amoy"})
    chains["amoy"].mint(1, ALICE.address, r.json()["tokenURI"], r.json()["promptHash"])
    chains["baseSepolia"].mint(1, BOB.address, r.json()["tokenURI"], r.json()["promptHash"])
    assert unlock_on(client, BOB, "baseSepolia").status_code == 500  # ciphertext is bound to amoy
    assert unlock_on(client, ALICE, "amoy").status_code == 200


def test_signature_for_one_network_cannot_unlock_on_the_other(two_nets):
    client, chains = two_nets
    r = client.post("/api/prepare", json={**BODY, "creator": ALICE.address, "network": "amoy"})
    chains["amoy"].mint(1, ALICE.address, r.json()["tokenURI"], r.json()["promptHash"])
    msg = client.get("/api/nonce", params={"token_id": 1, "address": ALICE.address, "network": "amoy"}).json()["message"]
    sig = Account.sign_message(encode_defunct(text=msg), ALICE.key).signature.hex()
    bad = client.post("/api/unlock", json={"token_id": 1, "address": ALICE.address, "signature": sig, "network": "baseSepolia"})
    assert bad.status_code == 401


def test_unknown_network_rejected(two_nets):
    client, _ = two_nets
    assert client.get("/api/nonce", params={"token_id": 1, "address": ALICE.address, "network": "solana"}).status_code == 400


def test_old_v1_prompts_still_unlock_on_original_network(env):
    client, chain = env
    data = prepare_and_mint(client, chain)
    # Rewrite the stored metadata as an old (v1, hash-only) box, like the existing demo tokens.
    file_id = data["tokenURI"].rsplit("/", 1)[-1]
    meta = client.get(f"/files/{file_id}").json()
    master = crypto_box.load_master_key(os.environ["MASTER_KEY"])
    meta["encrypted_prompt"] = crypto_box.encrypt_prompt(crypto_box.normalize_prompt(PROMPT), master, meta["prompt_hash"])
    meta["encrypted_prompt"]["v"] = 1
    target = next(p for p in Settings().storage_dir.rglob("*") if p.is_file() and file_id in p.name)
    target.write_text(json.dumps(meta))
    assert sign_unlock(client, ALICE).status_code == 200


def test_terms_and_privacy_pages_are_served(env):
    client, _ = env
    for path, title in (("/terms", "Terms of Service"), ("/privacy", "Privacy Policy")):
        r = client.get(path)
        assert r.status_code == 200 and title in r.text
