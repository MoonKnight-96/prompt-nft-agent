"""Two-network end-to-end check: two local Hardhat nodes + one server with NETWORKS=localhost,localhost2.

Start the nodes (8545 default chain 31337; 8546 with HARDHAT_CHAIN_ID=31338), deploy to both
(--network localhost and --network localhost2), start the server with NETWORKS=localhost,localhost2
and RPC_URL_LOCALHOST / RPC_URL_LOCALHOST2, then run:  server/.venv/bin/python scripts/e2e_two_networks.py
Uses Hardhat's well-known local test accounts (worthless, local only).
"""
import json
from pathlib import Path

import requests
from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
API = "http://127.0.0.1:8000"
NETS = {"localhost": "http://127.0.0.1:8545", "localhost2": "http://127.0.0.1:8546"}
PROMPT = "Act as a credit analyst. Score this borrower's cash flow coverage and list three red flags."
BODY = dict(title="Credit red-flag scan", description="Scores cash-flow coverage and lists red flags.",
            model="Claude", category="Finance", sample_output="DSCR 1.1x; red flags: ...", prompt=PROMPT)


def node(name):
    dep = json.loads((ROOT / "deployments" / f"{name}.json").read_text())
    w3 = Web3(Web3.HTTPProvider(NETS[name]))
    nft = w3.eth.contract(address=dep["promptNFT"], abi=dep["abi"]["promptNFT"])
    mkt = w3.eth.contract(address=dep["marketplace"], abi=dep["abi"]["marketplace"])
    return w3, nft, mkt


def send(w3, fn, sender, value=0):
    rcpt = w3.eth.wait_for_transaction_receipt(fn.transact({"from": sender, "value": value}))
    assert rcpt.status == 1
    return rcpt


def unlock(w3, network, addr, token_id):
    msg = requests.get(f"{API}/api/nonce", params={"token_id": token_id, "address": addr, "network": network}).json()["message"]
    sig = w3.eth.sign(addr, text=msg).hex()
    return requests.post(f"{API}/api/unlock", json={"token_id": token_id, "address": addr, "signature": sig, "network": network})


def check(label, ok):
    print(("PASS " if ok else "FAIL ") + label)
    assert ok, label


w1, nft1, mkt1 = node("localhost")
w2, nft2, mkt2 = node("localhost2")
alice, bob, mallory = w1.eth.accounts[1], w1.eth.accounts[2], w1.eth.accounts[3]

# 1. Alice mints + lists on network 1; Bob buys and unlocks.
prep = requests.post(f"{API}/api/prepare", json={**BODY, "creator": alice, "network": "localhost"}).json()
send(w1, nft1.functions.mint(prep["tokenURI"], prep["promptHash"], 500), alice)
tid = nft1.functions.totalMinted().call()
send(w1, nft1.functions.approve(mkt1.address, tid), alice)
price = Web3.to_wei(1, "ether")
send(w1, mkt1.functions.list(tid, price), alice)
send(w1, mkt1.functions.buy(tid), bob, value=price)
r = unlock(w1, "localhost", bob, tid)
check("buyer unlocks on network 1", r.status_code == 200 and r.json()["prompt"].startswith("Act as a credit analyst"))
check("seller locked out after sale", unlock(w1, "localhost", alice, tid).status_code == 403)
fee = mkt1.functions.proceeds(w1.eth.accounts[0]).call()
check("5% platform fee recorded", fee == price * 5 // 100)

# 2. Same prompt can't be minted again on network 2 through the site.
r = requests.post(f"{API}/api/prepare", json={**BODY, "creator": mallory, "network": "localhost2"})
check("duplicate across networks rejected (409)", r.status_code == 409)

# 3. Attack: Mallory copies the public tokenURI + hash and mints it directly on network 2's contract.
send(w2, nft2.functions.mint(prep["tokenURI"], prep["promptHash"], 0), mallory)
copy_id = nft2.functions.totalMinted().call()
check("cross-network copy cannot unlock", unlock(w2, "localhost2", mallory, copy_id).status_code != 200)

# 4. Attack: Mallory mints on network 1 pointing at the same tokenURI with a different hash.
send(w1, nft1.functions.mint(prep["tokenURI"], "0x" + "11" * 32, 0), mallory)
copy1 = nft1.functions.totalMinted().call()
check("same-network copied tokenURI cannot unlock (403)", unlock(w1, "localhost", mallory, copy1).status_code == 403)

# 5. A fresh prompt works end to end on network 2.
prep2 = requests.post(f"{API}/api/prepare", json={**BODY, "prompt": PROMPT + " Use a table.", "creator": alice, "network": "localhost2"}).json()
send(w2, nft2.functions.mint(prep2["tokenURI"], prep2["promptHash"], 0), alice)
t2 = nft2.functions.totalMinted().call()
check("owner unlocks on network 2", unlock(w2, "localhost2", alice, t2).status_code == 200)
check("network-2 token can't be unlocked as network 1", unlock(w1, "localhost", alice, t2).status_code != 200)
print("All two-network checks passed.")
