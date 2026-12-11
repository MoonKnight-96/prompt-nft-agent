"""Read-only pre-launch check for the live (real-money) networks. Sends no transactions, prints no secrets.

    server/.venv/bin/python scripts/preflight_live.py                 # checks polygon + base
    TARGETS=amoy,baseSepolia server/.venv/bin/python scripts/preflight_live.py   # dry run on test networks

Before the mainnet deploy it checks the RPC URLs, deployer balances, fee settings and keys.
After the deploy (deployments/<network>.json exists) it also checks the contracts on-chain:
code present, fee 5%, fee recipient, and that the marketplace points at the right NFT contract.
Optional: LIVE_MASTER_KEY=<new key> confirms the live site's key is valid and differs from the demo's.
"""
import json
import os
import sys
from pathlib import Path

from web3 import Web3

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import crypto_box  # noqa: E402

TEST_WALLET = "0x9418dF91B61d17d25eDFeE41f0d3F83BBB648DA1".lower()
NETS = {  # name: (rpc env var, chain id, coin, minimum deployer balance for deploy + verify)
    "polygon": ("POLYGON_RPC_URL", 137, "POL", 2.0),
    "base": ("BASE_RPC_URL", 8453, "ETH", 0.002),
    "amoy": ("AMOY_RPC_URL", 80002, "POL", 0.3),
    "baseSepolia": ("BASE_SEPOLIA_RPC_URL", 84532, "ETH", 0.0002),
}
MARKET_ABI = [
    {"name": n, "inputs": [], "outputs": [{"type": t}], "stateMutability": "view", "type": "function"}
    for n, t in (("feeBps", "uint96"), ("feeRecipient", "address"), ("nft", "address"), ("owner", "address"))
]

results = []


def report(ok, msg, warn=False):
    tag = "PASS" if ok else ("WARN" if warn else "FAIL")
    results.append(tag)
    print(f"  [{tag}] {msg}")


def load_env():
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    load_env()
    targets = [t.strip() for t in os.getenv("TARGETS", "polygon,base").split(",") if t.strip()]
    live = any(t in ("polygon", "base") for t in targets)

    print("Settings")
    fee_bps = os.getenv("PLATFORM_FEE_BPS", "")
    report(fee_bps == "500", f"PLATFORM_FEE_BPS is 500 (5%) [now: {fee_bps or 'not set'}]")
    recipient = os.getenv("FEE_RECIPIENT", "")
    if not Web3.is_address(recipient):
        report(False, "FEE_RECIPIENT is a valid address (the live wallet)")
    else:
        report(not live or recipient.lower() != TEST_WALLET, f"FEE_RECIPIENT {recipient} is not the test wallet")
    report(bool(os.getenv("ETHERSCAN_API_KEY")), "ETHERSCAN_API_KEY is set (verifies on Polygonscan and Basescan)")
    report(os.getenv("CONFIRM_MAINNET") != "yes",
           "CONFIRM_MAINNET is not saved in .env (type it only on the deploy command)", warn=True)

    deployer = None
    pk = os.getenv("DEPLOYER_PRIVATE_KEY", "")
    if pk:
        try:
            deployer = Web3().eth.account.from_key(pk).address
            report(True, f"Deployer key loads: {deployer}")
            report(not live or deployer.lower() != TEST_WALLET, "Deployer is not the test wallet", warn=True)
        except Exception:
            report(False, "DEPLOYER_PRIVATE_KEY is a valid key")
    else:
        report(False, "DEPLOYER_PRIVATE_KEY is set (remove it again right after the deploys)", warn=True)

    live_key = os.getenv("LIVE_MASTER_KEY", "")
    if live_key:
        try:
            crypto_box.load_master_key(live_key)
            report(live_key != os.getenv("MASTER_KEY", ""), "LIVE_MASTER_KEY is valid and differs from the demo key")
        except ValueError:
            report(False, "LIVE_MASTER_KEY is 32 bytes, base64-encoded")
    else:
        print("  [SKIP] LIVE_MASTER_KEY not given (optional check)")

    for name in targets:
        env_var, chain_id, coin, minimum = NETS[name]
        print(f"\n{name} (chain {chain_id})")
        url = os.getenv(env_var, "")
        if not url:
            report(False, f"{env_var} is set")
            continue
        w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 20}))
        try:
            got = w3.eth.chain_id
        except Exception as e:
            report(False, f"{env_var} answers ({type(e).__name__})")
            continue
        report(got == chain_id, f"{env_var} is chain {chain_id} [got {got}]")
        if got != chain_id:
            continue
        if deployer:
            bal = w3.from_wei(w3.eth.get_balance(deployer), "ether")
            report(bal >= minimum, f"Deployer balance {bal:.5f} {coin} (need about {minimum} {coin})")

        dep_file = ROOT / "deployments" / f"{name}.json"
        if not dep_file.exists():
            print(f"  [SKIP] deployments/{name}.json not found yet (contract checks run after the deploy)")
            continue
        dep = json.loads(dep_file.read_text())
        report(dep.get("chainId") == chain_id, f"deployments/{name}.json is for chain {chain_id}")
        nft, market = dep["promptNFT"], dep["marketplace"]
        report(len(w3.eth.get_code(nft)) > 0, f"PromptNFT has code at {nft}")
        report(len(w3.eth.get_code(market)) > 0, f"Marketplace has code at {market}")
        m = w3.eth.contract(address=Web3.to_checksum_address(market), abi=MARKET_ABI)
        report(m.functions.feeBps().call() == 500, "Marketplace fee is 5%")
        rec = m.functions.feeRecipient().call()
        report(Web3.is_address(recipient) and rec.lower() == recipient.lower(), f"Fee recipient on-chain is {rec}")
        report(m.functions.nft().call().lower() == nft.lower(), "Marketplace points at this PromptNFT")

    fails = results.count("FAIL")
    print(f"\n{results.count('PASS')} passed, {results.count('WARN')} warnings, {fails} failed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
