"""Prompt NFT server: encrypts prompts before minting, stores metadata, and
unlocks a prompt only for the wallet that currently owns the NFT.

Run:  uvicorn app:app --reload   (from the server/ folder)
"""
import json
import os
import secrets
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

from dotenv import load_dotenv
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from web3 import Web3

import crypto_box
from assist import Assistant, AssistError
from storage import Storage

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

NONCE_TTL = 300  # seconds


# Public facts about each supported chain, sent to the browser with /api/config.
NETWORKS = {
    "localhost": {"chainName": "Hardhat Local", "currency": "ETH", "testnet": True, "explorer": "",
                  "publicRpc": "http://127.0.0.1:8545"},
    "sepolia": {"chainName": "Ethereum Sepolia", "currency": "ETH", "testnet": True,
                "explorer": "https://sepolia.etherscan.io", "publicRpc": "https://ethereum-sepolia-rpc.publicnode.com"},
    "amoy": {"chainName": "Polygon Amoy", "currency": "POL", "testnet": True,
             "explorer": "https://amoy.polygonscan.com", "publicRpc": "https://rpc-amoy.polygon.technology"},
    "polygon": {"chainName": "Polygon", "currency": "POL", "testnet": False,
                "explorer": "https://polygonscan.com", "publicRpc": "https://polygon-rpc.com"},
    "baseSepolia": {"chainName": "Base Sepolia", "currency": "ETH", "testnet": True,
                    "explorer": "https://sepolia.basescan.org", "publicRpc": "https://sepolia.base.org"},
    "base": {"chainName": "Base", "currency": "ETH", "testnet": False,
             "explorer": "https://basescan.org", "publicRpc": "https://mainnet.base.org"},
}
ZERO_ADDRESS = "0x0000000000000000000000000000000000000000"


class Settings:
    """NETWORKS=polygon,base runs one site on several networks (the first is the default).
    NETWORK=sepolia (single network) still works as before.
    Per-network settings: RPC_URL_<NAME> (private, server only) and PUBLIC_RPC_URL_<NAME> (sent to
    browsers; never put an API key in it). <NAME> is the network name in capitals, e.g. RPC_URL_POLYGON.
    The default network also falls back to plain RPC_URL / PUBLIC_RPC_URL."""

    def __init__(self):
        self.master_key = crypto_box.load_master_key(os.environ["MASTER_KEY"])
        names = [n.strip() for n in os.getenv("NETWORKS", "").split(",") if n.strip()]
        self.networks = names or [os.getenv("NETWORK", "localhost")]
        self.network = self.networks[0]  # default network
        self.public_base_url = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000")
        self.pinata_jwt = os.getenv("PINATA_JWT", "")
        self.storage_dir = Path(os.getenv("STORAGE_DIR", ROOT / "server" / "storage"))
        self.rpc_urls, self.public_rpc_urls, self.deployment_files = {}, {}, {}
        for name in self.networks:
            up, default = name.upper(), name == self.network
            known = NETWORKS.get(name, {}).get("publicRpc")
            rpc = os.getenv(f"RPC_URL_{up}") or (os.getenv("RPC_URL") if default else None) or known \
                or "http://127.0.0.1:8545"
            # Read-only RPC given to browsers so people can browse without a wallet.
            self.public_rpc_urls[name] = (os.getenv(f"PUBLIC_RPC_URL_{up}")
                                          or (os.getenv("PUBLIC_RPC_URL") if default else None) or known or rpc)
            self.rpc_urls[name] = rpc
            single = len(self.networks) == 1 and os.getenv("DEPLOYMENT_FILE")
            self.deployment_files[name] = Path(single or ROOT / "deployments" / f"{name}.json")
        # Kept for older callers/tests that expect one network.
        self.rpc_url = self.rpc_urls[self.network]
        self.public_rpc_url = self.public_rpc_urls[self.network]
        self.deployment_file = self.deployment_files[self.network]


class Chain:
    """Thin wrapper so tests can swap in a fake."""

    def __init__(self, rpc_url: str, deployment: dict):
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.nft = self.w3.eth.contract(address=deployment["promptNFT"], abi=deployment["abi"]["promptNFT"])

    def owner_of(self, token_id: int) -> str:
        return self.nft.functions.ownerOf(token_id).call()

    def token_uri(self, token_id: int) -> str:
        return self.nft.functions.tokenURI(token_id).call()

    def token_by_hash(self, prompt_hash: str) -> int:
        return self.nft.functions.tokenByPromptHash(prompt_hash).call()


class PrepareRequest(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    description: str = Field(min_length=10, max_length=600)
    model: str = Field(min_length=2, max_length=60)
    category: str = Field(min_length=2, max_length=40)
    sample_output: str = Field(min_length=1, max_length=2000)
    prompt: str = Field(min_length=20, max_length=8000)
    creator: str
    network: Optional[str] = Field(default=None, max_length=40)


class AssistRequest(BaseModel):
    idea: str = Field(min_length=10, max_length=1000)
    category: str = Field(default="", max_length=40)
    model: str = Field(default="", max_length=60)


class UnlockRequest(BaseModel):
    token_id: int = Field(ge=1)
    address: str
    signature: str
    network: Optional[str] = Field(default=None, max_length=40)


def unlock_message(token_id: int, address: str, nonce: str, issued: int, domain: str = "localhost",
                   scheme: str = "http", chain_id: int = 1) -> str:
    """Sign-In with Ethereum (EIP-4361) message. Wallets recognise this format, show the requesting
    domain and warn only if it doesn't match the site, so honest use isn't flagged as suspicious."""
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    return (
        f"{domain} wants you to sign in with your Ethereum account:\n"
        f"{address}\n\n"
        f"Unlock prompt NFT #{token_id}. This only proves you own it: no transaction, no gas, no approval.\n\n"
        f"URI: {scheme}://{domain}\n"
        "Version: 1\n"
        f"Chain ID: {chain_id}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {iso(issued)}\n"
        f"Expiration Time: {iso(issued + NONCE_TTL)}"
    )


def create_app(settings: Optional[Settings] = None, chain=None, storage: Optional[Storage] = None,
               assistant: Optional[Assistant] = None, chains: Optional[Dict[str, object]] = None) -> FastAPI:
    settings = settings or Settings()
    assistant = assistant or Assistant()
    deployments: Dict[str, dict] = {}
    for name, f in settings.deployment_files.items():
        if f.exists():
            deployments[name] = json.loads(f.read_text())
    chains = dict(chains or {})
    if chain is not None:
        chains.setdefault(settings.network, chain)
    for name, dep in deployments.items():
        if name not in chains:
            chains[name] = Chain(settings.rpc_urls[name], dep)
    storage = storage or Storage(settings.storage_dir, settings.public_base_url, settings.pinata_jwt)
    # (network, token, address) -> (exact message, issued)
    nonces: Dict[Tuple[str, int, str], Tuple[str, int]] = {}

    app = FastAPI(title="Vaulted")

    def pick(network: Optional[str]) -> str:
        name = network or settings.network
        if name not in settings.networks:
            raise HTTPException(400, f"Unknown network: {name}")
        return name

    def need_chain(name: str):
        if name not in chains:
            raise HTTPException(503, f"Contracts not deployed on {name} yet")
        return chains[name]

    def chain_facts(name: str) -> Tuple[int, str]:
        dep = deployments.get(name, {})
        return int(dep.get("chainId", 1)), dep.get("promptNFT", ZERO_ADDRESS)

    def public_network(name: str) -> dict:
        dep = deployments[name]
        return {
            "network": dep["network"],
            "chainId": dep["chainId"],
            "promptNFT": dep["promptNFT"],
            "marketplace": dep["marketplace"],
            "abi": dep["abi"],
            "rpcUrl": settings.public_rpc_urls[name],
            **{k: v for k, v in NETWORKS.get(name, NETWORKS["localhost"]).items() if k != "publicRpc"},
        }

    @app.get("/api/config")
    def config():
        live = [n for n in settings.networks if n in deployments]
        if not live:
            raise HTTPException(503, "Contracts not deployed for this network yet")
        default = settings.network if settings.network in deployments else live[0]
        return {
            # Top-level fields describe the default network (older pages read these).
            **public_network(default),
            "defaultNetwork": default,
            "networks": [public_network(n) for n in live],
            "storage": storage.mode,
            "assist": assistant.enabled,
            # Public WalletConnect (Reown Cloud) project ID; enables "Connect with QR code". Not a secret.
            "walletConnectProjectId": os.getenv("WALLETCONNECT_PROJECT_ID", "").strip(),
            "operator": ({"name": os.getenv("OPERATOR_NAME"), "termsUrl": os.getenv("OPERATOR_TERMS_URL", ""),
                          "contact": os.getenv("OPERATOR_CONTACT", "")} if os.getenv("OPERATOR_NAME") else None),
            # Non-secret diagnostics: which commit is running, whether the key is present.
            "version": os.getenv("RENDER_GIT_COMMIT", "local")[:7],
            "assistKeySet": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
        }

    @app.post("/api/assist")
    def assist(req: AssistRequest, request: Request):
        # Behind Render's proxy: the last X-Forwarded-For hop is the address the
        # proxy saw (earlier hops can be forged by the visitor). The global daily
        # cap in RateLimiter is the hard backstop either way.
        fwd = request.headers.get("x-forwarded-for", "")
        client_id = fwd.split(",")[-1].strip() or (request.client.host if request.client else "unknown")
        try:
            return assistant.draft(req.idea, req.category, req.model, client_id)
        except AssistError as e:
            raise HTTPException(e.status, e.message)

    @app.post("/api/prepare")
    def prepare(req: PrepareRequest):
        if not Web3.is_address(req.creator):
            raise HTTPException(400, "Invalid creator address")
        name = pick(req.network)
        need_chain(name)
        phash = crypto_box.prompt_hash(req.prompt)
        # One prompt, one NFT, across every network this site runs on.
        for other, c in chains.items():
            try:
                existing = c.token_by_hash(phash)
            except Exception:
                raise HTTPException(503, f"Could not check {other} for duplicates. Try again in a minute.")
            if existing:
                raise HTTPException(409, f"This prompt is already minted as token #{existing} on {other}")
        chain_id, nft_addr = chain_facts(name)
        box = crypto_box.encrypt_prompt(crypto_box.normalize_prompt(req.prompt), settings.master_key,
                                        crypto_box.binding(phash, chain_id, nft_addr))
        metadata = {
            "name": req.title,
            "description": req.description,
            "attributes": [
                {"trait_type": "Model", "value": req.model},
                {"trait_type": "Category", "value": req.category},
                {"trait_type": "Prompt length", "value": len(req.prompt)},
            ],
            "sample_output": req.sample_output,
            "creator": Web3.to_checksum_address(req.creator),
            "prompt_hash": phash,
            "chain_id": chain_id,
            "contract": nft_addr,
            "encrypted_prompt": box,
        }
        uri = storage.put_json(metadata, f"prompt-{phash[:10]}")
        return {"tokenURI": uri, "promptHash": phash, "network": name}

    @app.get("/api/nonce")
    def nonce(token_id: int, address: str, request: Request, network: Optional[str] = None):
        if not Web3.is_address(address):
            raise HTTPException(400, "Invalid address")
        name = pick(network)
        addr = Web3.to_checksum_address(address)
        n, issued = secrets.token_hex(16), int(time.time())
        # Bind the message to the host the visitor actually sees, so the wallet's domain check passes.
        host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost"
        scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
        msg = unlock_message(token_id, addr, n, issued, host.split(",")[0].strip(), scheme.split(",")[0].strip(),
                             chain_facts(name)[0])
        nonces[(name, token_id, addr)] = (msg, issued)
        return {"message": msg}

    @app.post("/api/unlock")
    def unlock(req: UnlockRequest):
        if not Web3.is_address(req.address):
            raise HTTPException(400, "Invalid address")
        name = pick(req.network)
        addr = Web3.to_checksum_address(req.address)
        entry = nonces.pop((name, req.token_id, addr), None)  # single use
        if not entry or time.time() - entry[1] > NONCE_TTL:
            raise HTTPException(401, "Unlock request expired. Try again.")
        msg = entry[0]
        try:
            signer = Account.recover_message(encode_defunct(text=msg), signature=req.signature)
        except Exception:
            raise HTTPException(401, "Bad signature")
        if signer != addr:
            raise HTTPException(401, "Signature does not match wallet")
        c = need_chain(name)
        try:
            owner = c.owner_of(req.token_id)
        except Exception:
            raise HTTPException(404, "Token not found")
        if Web3.to_checksum_address(owner) != addr:
            raise HTTPException(403, "Only the current owner can unlock this prompt")
        try:
            meta = storage.fetch(c.token_uri(req.token_id))
            phash, box = meta["prompt_hash"], meta["encrypted_prompt"]
        except Exception:
            raise HTTPException(500, "Could not read this prompt's metadata")
        # The contract records which token owns each prompt hash. A token that merely points at
        # someone else's metadata (copied tokenURI) is not that token, so it can't unlock it.
        try:
            original = c.token_by_hash(phash)
        except Exception:
            raise HTTPException(503, "Could not verify this prompt on-chain. Try again in a minute.")
        if int(original) != req.token_id:
            raise HTTPException(403, "This token is a copy; the prompt belongs to another token")
        if box.get("v") == 1:
            # Old prompts (before network binding) only unlock on the site's original network.
            if name != settings.network:
                raise HTTPException(403, "This prompt can only be unlocked on its original network")
            aad = phash
        else:
            aad = crypto_box.binding(phash, *chain_facts(name))
        try:
            prompt = crypto_box.decrypt_prompt(box, settings.master_key, aad)
        except Exception:
            raise HTTPException(500, "Could not decrypt this prompt")
        return {"token_id": req.token_id, "prompt": prompt, "network": name}

    @app.get("/files/{file_id}")
    def files(file_id: str):
        try:
            return JSONResponse(storage.get_local(file_id))
        except (FileNotFoundError, OSError):
            raise HTTPException(404, "Not found")

    web_dir = ROOT / "web"
    if web_dir.exists():
        app.mount("/static", StaticFiles(directory=web_dir), name="static")

        @app.get("/")
        def index():
            return FileResponse(web_dir / "index.html")

        @app.get("/terms")
        def terms():
            return FileResponse(web_dir / "terms.html")

        @app.get("/privacy")
        def privacy():
            return FileResponse(web_dir / "privacy.html")

    return app


if os.getenv("MASTER_KEY"):
    app = create_app()
