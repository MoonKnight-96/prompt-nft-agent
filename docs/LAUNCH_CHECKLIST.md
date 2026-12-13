# Launch checklist: Vaulted on Polygon + Base

One site (vaultedprompt.com) with a network switch. Polygon is the default; Base is the second network.
Target: everything ready by **December 27, 2026**. Real money stays off until **Gate 0** is cleared.

Tick every box before running a deploy with `CONFIRM_MAINNET=yes`.

## Gate 0: permission to run it (F-1 → OPT)
- [ ] OPT EAD card received and the OPT start date has passed
- [ ] UTD ISSO (or an immigration attorney) confirmed in writing that running Vaulted as self-employment on OPT is allowed
      (related to the degree, at least 20 hrs/week if it is the OPT employment, reported in the SEVP portal)
- [ ] Until both are done: no real-money deploy, no fees collected, no sales
- ISSO email is ready as a Gmail draft ("OPT question: self-employment running my own web platform"); fill in the EAD and UTD details, add the ISSO address, send

## Accounts (all in Krishna's name, 2-factor authentication on)
- [ ] Live wallet, separate from the test wallet (a hardware wallet is safer); recovery phrase on paper, stored offline
- [ ] US exchange account (Coinbase or Kraken) to buy POL and ETH for network fees and to cash out fees
- [ ] Alchemy apps: Polygon mainnet, Base mainnet, Polygon Amoy, Base Sepolia
- [ ] Render Starter plan ($7/month) for the live site
- [ ] Pinata (IPFS) and Etherscan API v2 key (covers Polygonscan and Basescan)
- [ ] Anthropic key for AI assist with a monthly spend limit (or leave AI assist off)
- [ ] Support email for the site (for example support@vaultedprompt.com)

## Keys
- [ ] NEW `MASTER_KEY` for the live site (never reuse the demo's), backed up offline in two places.
      Make it on your own machine: `cd server && .venv/bin/python -c "import crypto_box; print(crypto_box.new_master_key())"`
      Losing it means no prompt minted on the live site can ever be unlocked again.
- [ ] Deployer key removed from `.env` right after the mainnet deploys

## Rehearsal on test networks (both must pass)
- [x] Free test POL (Amoy) and test ETH (Base Sepolia) in the test wallet
- [x] Contracts deployed and verified on Amoy and on Base Sepolia, fee 5% (Dec 11; addresses in README)
- [x] On EACH network: mint → list → buy from a second wallet → unlock → seller locked out → withdraw (`scripts/rehearsal_testnets.py`, Dec 11)
- [x] The same prompt can't be minted on the second network (duplicate check, Dec 11)
- [x] `TARGETS=amoy,baseSepolia scripts/preflight_live.py`: 22/22 checks passed (Dec 11)
- [x] Public rehearsal site from `render.rehearsal.yaml` (free plan, `NETWORKS=amoy,baseSepolia`), e.g. test.vaultedprompt.com; the switch shows both (live Dec 13: https://vaulted-rehearsal.onrender.com, both networks in the switch)
- [ ] The same full flow done by hand in a browser wallet on the rehearsal site
- [ ] WalletConnect QR works on a phone for both networks

## Legal and tax (US)
- [x] Terms of service and privacy policy written for a US (Texas) operator: served at /terms and /privacy (`web/terms.html`, `web/privacy.html`)
- [ ] Terms and privacy reviewed (a lawyer, or at least the UTD student legal services); `OPERATOR_TERMS_URL=https://vaultedprompt.com/terms`
- [ ] Checked with a lawyer whether any money-transmitter or other licence applies (the contracts pay sellers directly; Vaulted never holds user funds)
- [ ] Tax setup: fee income is self-employment income; keep records of every fee withdrawal (USD value on the day received)
- [ ] Copyright/takedown contact in `OPERATOR_CONTACT`

## Security
- [ ] Contract security review done, or a recorded decision to launch small first (low price caps, watch closely)
- [ ] Fee recipient (`FEE_RECIPIENT`) is the live wallet; fee 5% (the contract maximum)

## Go-live (after Gate 0)
- [ ] `server/.venv/bin/python scripts/preflight_live.py` passes before the deploy (RPCs, balances, 5% fee, fee recipient, keys)
- [ ] Deploy with the fee written out: `PLATFORM_FEE_BPS=500 CONFIRM_MAINNET=yes ./node_modules/.bin/hardhat run scripts/deploy.js --network polygon` (then `--network base`); the script refuses any other fee on mainnet
- [ ] Run `preflight_live.py` again: it now also checks the deployed contracts on-chain
- [ ] Deploy and verify on Polygon and Base; commit `deployments/polygon.json` and `deployments/base.json`
- [ ] Render service from `render.live.yaml` (Starter plan), all secrets set
- [ ] vaultedprompt.com moved from the demo service to the live service; the demo moves to a subdomain (for example demo.vaultedprompt.com)
- [ ] `/api/config` shows both networks with `testnet: false`
- [ ] One small real purchase tested on each network
- [ ] vaultedprompt.com added to the Reown (WalletConnect) allowlist
