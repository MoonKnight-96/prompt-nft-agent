"""Launch rehearsal on the public test networks (Polygon Amoy + Base Sepolia) through one server.

Needs: contracts in deployments/amoy.json + deployments/baseSepolia.json, a server running with
NETWORKS=amoy,baseSepolia on API (default http://127.0.0.1:8000), and in .env DEPLOYER_PRIVATE_KEY
(seller, holds test funds) and E2E_BUYER_KEY (buyer; topped up from the seller here).
Run: server/.venv/bin/python scripts/rehearsal_testnets.py
"""
import json
import os
import time
from pathlib import Path

import requests
from dotenv import dotenv_values
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
ENV = dotenv_values(ROOT / ".env")
API = os.getenv("API", "http://127.0.0.1:8000")
SELLER, BUYER = Account.from_key(ENV["DEPLOYER_PRIVATE_KEY"]), Account.from_key(ENV["E2E_BUYER_KEY"])
NETS = {
    "amoy": {"rpc": "https://polygon-amoy-bor-rpc.publicnode.com", "price": Web3.to_wei("0.001", "ether"),
             "topup": Web3.to_wei("0.03", "ether"), "tip": Web3.to_wei(40, "gwei"), "cap": Web3.to_wei(120, "gwei")},
    "baseSepolia": {"rpc": "https://sepolia.base.org", "price": Web3.to_wei("0.00001", "ether"),
                    "topup": Web3.to_wei("0.00005", "ether"), "tip": Web3.to_wei(0.002, "gwei"), "cap": Web3.to_wei(0.05, "gwei")},
}
STAMP = time.strftime("%Y-%m-%d %H:%M:%S")
NONCES = {}  # public RPCs are load-balanced and can report stale counts, so track nonces here


def check(label, ok):
    print(("PASS " if ok else "FAIL ") + label, flush=True)
    assert ok, label


def send(w3, net, acct, fn=None, to=None, value=0):
    key = (w3.eth.chain_id, acct.address)
    if key not in NONCES:
        NONCES[key] = w3.eth.get_transaction_count(acct.address, "pending")
    nonce, NONCES[key] = NONCES[key], NONCES[key] + 1
    tx = {"from": acct.address, "value": value, "nonce": nonce,
          "chainId": w3.eth.chain_id, "maxPriorityFeePerGas": net["tip"], "maxFeePerGas": net["cap"]}
    if fn is not None:
        tx = fn.build_transaction(tx)
    else:
        tx.update(to=to, gas=21000)
    s = acct.sign_transaction(tx)
    h = w3.eth.send_raw_transaction(getattr(s, "raw_transaction", None) or s.rawTransaction)
    r = w3.eth.wait_for_transaction_receipt(h, timeout=300)
    assert r.status == 1, f"tx failed {h.hex()}"
    return r


def unlock(name, acct, token_id):
    msg = requests.get(f"{API}/api/nonce", params={"token_id": token_id, "address": acct.address, "network": name}).json()["message"]
    sig = Account.sign_message(encode_defunct(text=msg), acct.key).signature.hex()
    return requests.post(f"{API}/api/unlock", json={"token_id": token_id, "address": acct.address, "signature": sig, "network": name})


minted = {}
ONLY = [n for n in os.getenv("ONLY", "").split(",") if n]
for name, net in NETS.items():
    if ONLY and name not in ONLY:
        continue
    print(f"== {name}", flush=True)
    dep = json.loads((ROOT / "deployments" / f"{name}.json").read_text())
    w3 = Web3(Web3.HTTPProvider(net["rpc"]))
    nft = w3.eth.contract(address=dep["promptNFT"], abi=dep["abi"]["promptNFT"])
    mkt = w3.eth.contract(address=dep["marketplace"], abi=dep["abi"]["marketplace"])
    if w3.eth.get_balance(BUYER.address) < net["topup"]:
        send(w3, net, SELLER, to=BUYER.address, value=net["topup"])
    prompt = f"Rehearsal {name} {STAMP}: act as a model validator and list three tests for a PD model's calibration."
    prep = requests.post(f"{API}/api/prepare", json=dict(
        title=f"Rehearsal prompt ({name})", description="Launch rehearsal on a test network.", model="Claude",
        category="Finance", sample_output="1. Binomial test by grade ...", prompt=prompt,
        creator=SELLER.address, network=name)).json()
    rc = send(w3, net, SELLER, nft.functions.mint(prep["tokenURI"], prep["promptHash"], 500))
    tid = nft.events.PromptMinted().process_receipt(rc)[0]["args"]["tokenId"]
    minted[name] = (prompt, tid)
    send(w3, net, SELLER, nft.functions.approve(mkt.address, tid))
    send(w3, net, SELLER, mkt.functions.list(tid, net["price"]))
    send(w3, net, BUYER, mkt.functions.buy(tid), value=net["price"])
    check(f"{name}: buyer owns token #{tid}", nft.functions.ownerOf(tid).call() == BUYER.address)
    r = unlock(name, BUYER, tid)
    check(f"{name}: buyer unlocks the prompt", r.status_code == 200 and r.json()["prompt"].startswith("Rehearsal"))
    check(f"{name}: seller locked out", unlock(name, SELLER, tid).status_code == 403)
    owed = mkt.functions.proceeds(SELLER.address).call()
    check(f"{name}: seller has proceeds to withdraw", owed > 0)
    send(w3, net, SELLER, mkt.functions.withdraw())
    check(f"{name}: withdraw emptied proceeds", mkt.functions.proceeds(SELLER.address).call() == 0)
    print(f"   explorer: {dep.get('network')} token #{tid}", flush=True)

first = next(iter(minted))
other = next(n for n in NETS if n != first)
r = requests.post(f"{API}/api/prepare", json=dict(title="Dup", description="Duplicate across networks.", model="Claude",
                  category="Finance", sample_output="x", prompt=minted[first][0], creator=BUYER.address, network=other))
check("same prompt blocked on the other network (409)", r.status_code == 409)
print("Rehearsal passed on both networks.")
