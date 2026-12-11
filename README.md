# Vaulted: Prompt NFT Market

_Own the prompt, not just the picture._

Sell AI prompts as NFTs. Not images: the **prompt text itself** is the asset.

Buyers see a title, description, target model and a sample output. The prompt is
encrypted, and only the wallet that currently owns the NFT can unlock it. When the
NFT is resold, the new owner gets access, the previous owner loses it, and the
original creator earns a royalty.

**Live demo (Ethereum Sepolia test network, no real money):** https://vaultedprompt.com

## Case study

**Problem.** Prompts are valuable intellectual property, but sharing one means giving it away. Existing
"prompt marketplaces" deliver the text in plain form, so a buyer can resell it freely and the creator
earns nothing further.

**Approach.** Make the prompt itself the asset: each prompt is an NFT whose content stays encrypted,
readable only by whoever owns the token *right now*. Ownership changes on-chain, and access follows it
automatically. Resales pay the creator a royalty.

**Key design decisions**
| Decision | Why |
|---|---|
| Envelope encryption (AES-256-GCM), key bound to the prompt hash | Each prompt has its own data key; a ciphertext can't be swapped onto another token |
| Unlock = Sign-In with Ethereum (EIP-4361) + `ownerOf` check on-chain | Proves wallet control without gas; single-use nonce and 5-minute expiry stop replay |
| Fixed-price listings without escrow, pull-based payouts | Seller keeps the NFT until sale; withdrawals avoid reentrancy and failed-transfer risk |
| ERC-2981 royalties, capped fees (10% royalty, 5% platform) | Creators earn on resales; caps are enforced in the contract, not by policy |
| Per-token approvals, no `setApprovalForAll` from the site | Avoids the wallet-drainer pattern that wallet security scanners flag |
| Keccak hash of the normalized prompt on-chain | Blocks exact duplicates without revealing the prompt |
| One site, several networks (Polygon + Base) with a network switch | Buyers pay in the currency they already hold (POL or ETH); one prompt can't be sold on both |
| AI assist (Claude, structured JSON output) with per-visitor and daily limits | Lowers the effort to list; API key stays server-side, abuse is rate-limited |

**Results**
- Contracts deployed and **verified** on Etherscan, Polygonscan (Amoy) and Basescan (Base Sepolia); 11 contract tests and 20 server tests.
- A scripted **live end-to-end test on Sepolia**: encrypt → IPFS → mint → list → second wallet buys → buyer
  unlocks, seller is locked out → seller withdraws.
- **Multi-network launch rehearsal passed** on Polygon Amoy and Base Sepolia through one server: mint → list → buy →
  unlock → seller locked out → withdraw on each, and the same prompt is refused on the second network.
- Found and fixed a copy attack in review: a token pointing at another token's metadata could unlock it. Unlock now
  checks the on-chain prompt-hash owner, and ciphertext is bound to the network and contract.

**What I'd do next:** threshold encryption (e.g. Lit Protocol) so no single server holds the master key,
paraphrase detection for duplicates, and an independent contract audit before handling real funds.

## How it works

```
Creator ──prompt──▶ Server ──encrypt (AES-256-GCM)──▶ metadata JSON ──▶ IPFS / storage
   │                                                                     │
   └──mint(tokenURI, promptHash, royalty)──▶ PromptNFT (ERC-721 + ERC-2981)
                                                 │
Buyer ──buy(tokenId) + ETH──▶ PromptMarketplace ─┘  (fee + royalty + seller payout)

Owner ──signs "unlock #id" message──▶ Server checks signature + ownerOf(id) on-chain
                                       └──▶ decrypts and returns the prompt
```

| Part | What it does |
|---|---|
| `contracts/PromptNFT.sol` | ERC-721 token per prompt. Stores the creator, an ERC-2981 royalty (max 10%), and a hash of the normalized prompt that blocks exact duplicates. |
| `contracts/PromptMarketplace.sol` | Fixed-price listings without escrow. On sale it credits seller, creator royalty and platform fee (max 5%), paid out with a pull-based `withdraw()`. Reentrancy-guarded; stale listings can't be bought. |
| `server/` (FastAPI) | Encrypts each prompt with its own key (envelope encryption, bound to the prompt hash), stores metadata on IPFS via Pinata or locally, and unlocks prompts only after verifying a wallet signature and on-chain ownership. Single-use nonces stop replay. |
| `web/` | Plain HTML/JS + ethers.js. Browse, mint, list, buy, unlock, withdraw. |
| `server/assist.py` | **AI assist**: a creator types a rough idea and Claude (Opus 5.5, structured JSON output) drafts the title, description, full prompt and a sample output. The creator edits it before minting. Rate-limited per visitor and per day; the API key stays on the server. |

## Security notes

- The prompt is never on-chain or in public metadata, only its ciphertext and a keccak256 hash.
- Unlock requires a fresh signed message (5-minute, single-use nonce) **and** `ownerOf(tokenId)` on-chain.
- Unlock also requires `tokenByPromptHash(hash) == tokenId`, so a token that merely copies another token's `tokenURI` can't unlock it.
- Ciphertext is bound (AES-GCM associated data) to the prompt hash, chain ID and NFT contract, so metadata copied to another network won't decrypt.
- The server never fetches arbitrary URLs from token metadata (IPFS or its own files only).
- Trade-off: the server holds the master key, so it's a trusted party. A decentralized version could use threshold encryption (for example Lit Protocol).
- The prompt hash blocks exact copies (ignoring whitespace), not paraphrases.

## Run locally

Requirements: Node 18+ and Python 3.9+.

```bash
npm install
python3 -m venv server/.venv && server/.venv/bin/pip install -r server/requirements.txt
cp .env.example .env        # then set MASTER_KEY (command is in the file)

npx hardhat test            # 11 contract tests
(cd server && .venv/bin/python -m pytest -q)   # 12 server tests

npx hardhat node                                   # terminal 1: local chain
npx hardhat run scripts/deploy.js --network localhost
(cd server && .venv/bin/uvicorn app:app --port 8000)   # terminal 2
server/.venv/bin/python scripts/e2e_local.py        # full mint → buy → unlock check
```

Open http://127.0.0.1:8000 and connect MetaMask to `localhost:8545` (chain 31337).

## Deploy to Sepolia (test network)

1. Make a **separate test wallet** in MetaMask and get free Sepolia ETH from a faucet.
2. In `.env`, set `SEPOLIA_RPC_URL` (Alchemy or Infura), `DEPLOYER_PRIVATE_KEY` (test wallet only),
   `NETWORK=sepolia`, `RPC_URL`, `PUBLIC_RPC_URL` (a public endpoint) and `PINATA_JWT`.
3. `npx hardhat run scripts/deploy.js --network sepolia`
4. Start the server and open the site.

## Tech

Solidity 0.8.24 · OpenZeppelin 5 · Hardhat · Python FastAPI · Claude API · cryptography (AES-GCM) · web3.py · ethers.js v6 · IPFS (Pinata)

## Live on Sepolia (test network)

Both contracts are **verified on Etherscan**: the published source matches the deployed bytecode.

| Contract | Address |
|---|---|
| PromptNFT | [0x34dd0f30e8d5F76f2748EC51e48201e784b3B783](https://sepolia.etherscan.io/address/0x34dd0f30e8d5F76f2748EC51e48201e784b3B783#code) |
| PromptMarketplace | [0x0eD541aA47db24710268f9bD94Be71b02fAB5c27](https://sepolia.etherscan.io/address/0x0eD541aA47db24710268f9bD94Be71b02fAB5c27#code) |

`scripts/e2e_sepolia.py` runs the full flow live: encrypt and pin metadata to IPFS, mint, list,
a second wallet buys, the buyer unlocks the prompt and the seller is locked out, the seller withdraws.
Latest live run: [mint](https://sepolia.etherscan.io/tx/0xe42991eadd168ef7e38c574b3adaf0cfa64acc5e3cda1c96923b9612946ec0e4),
[purchase](https://sepolia.etherscan.io/tx/0x179e80d07bc328ab70fedc07cdf88186ba4148cbe15f1f51e7cc3fedb1b35fcc).

## Test deployments for the Polygon + Base launch (5% platform fee)

| Network | PromptNFT | PromptMarketplace |
|---|---|---|
| Polygon Amoy | [0x1Ce65f2E9400bbF22154B8cfAF23eCeD6cDC125A](https://amoy.polygonscan.com/address/0x1Ce65f2E9400bbF22154B8cfAF23eCeD6cDC125A#code) | [0x6BF1B9dE29B2D68167284e5550a71A86572aC390](https://amoy.polygonscan.com/address/0x6BF1B9dE29B2D68167284e5550a71A86572aC390#code) |
| Base Sepolia | [0xfB36315112a4f8b1104A3309DF435627cD44AACC](https://sepolia.basescan.org/address/0xfB36315112a4f8b1104A3309DF435627cD44AACC#code) | [0x1Ce65f2E9400bbF22154B8cfAF23eCeD6cDC125A](https://sepolia.basescan.org/address/0x1Ce65f2E9400bbF22154B8cfAF23eCeD6cDC125A#code) |

`scripts/rehearsal_testnets.py` runs the full flow on both through one server (`NETWORKS=amoy,baseSepolia`);
`scripts/e2e_two_networks.py` does the same on two local Hardhat nodes, including the copy attacks.

## Going live on Polygon + Base

- `docs/HANDOVER.md`: operator guide (accounts, Amoy rehearsal, Polygon mainnet deploy, hosting, operations)
- `docs/LAUNCH_CHECKLIST.md`: tick every box before a real-money deploy
- `docs/legal/`: draft transfer-of-rights, terms of service and privacy policy (for a lawyer's review)
- `render.live.yaml`: Render blueprint for the live site (Polygon + Base, one site with a network switch); `render.yaml` stays the Sepolia demo
- Networks: `sepolia`, `amoy` and `baseSepolia` (test), `polygon` and `base` (mainnet, protected by `CONFIRM_MAINNET=yes`).
  One server runs several with `NETWORKS=polygon,base` (first = default).
- `web/media/hero.mp4` (optional): drop in an AI-generated loop video and it plays in the hero

## Hosting

`render.yaml` deploys the server and website to Render. Set the secret values (`MASTER_KEY`,
`RPC_URL`, `PINATA_JWT`, `PUBLIC_BASE_URL`) in the Render dashboard.

## Status

Testnet only. No real funds. A Polygon + Base launch is prepared and rehearsed on test networks; real-money
deployment waits on final legal checks.

## License

Copyright (c) 2026 Krishna Chaitanya Uppalapati. **All rights reserved.** The code is public for viewing and evaluation only; see [LICENSE](LICENSE). Third-party libraries keep their own licenses.
