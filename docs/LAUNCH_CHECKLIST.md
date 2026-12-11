# Launch checklist: Vaulted on Polygon + Base

One site (vaultedprompt.com) with a network switch. Polygon is the default; Base is the second network.
Target: everything ready by **December 27, 2026**. Real money stays off until **Gate 0** is cleared.

Tick every box before running a deploy with `CONFIRM_MAINNET=yes`.

## Gate 0: permission to run it (F-1 → OPT)
- [ ] OPT EAD card received and the OPT start date has passed
- [ ] UTD ISSO (or an immigration attorney) confirmed in writing that running Vaulted as self-employment on OPT is allowed
      (related to the degree, at least 20 hrs/week if it is the OPT employment, reported in the SEVP portal)
- [ ] Until both are done: no real-money deploy, no fees collected, no sales

## Accounts (all in Krishna's name, 2-factor authentication on)
- [ ] Live wallet, separate from the test wallet (a hardware wallet is safer); recovery phrase on paper, stored offline
- [ ] US exchange account (Coinbase or Kraken) to buy POL and ETH for network fees and to cash out fees
- [ ] Alchemy apps: Polygon mainnet, Base mainnet, Polygon Amoy, Base Sepolia
- [ ] Render Starter plan ($7/month) for the live site
- [ ] Pinata (IPFS) and Etherscan API v2 key (covers Polygonscan and Basescan)
- [ ] Anthropic key for AI assist with a monthly spend limit (or leave AI assist off)
- [ ] Support email for the site (for example support@vaultedprompt.com)

## Keys
- [ ] NEW `MASTER_KEY` for the live site (never reuse the demo's), backed up offline in two places
- [ ] Deployer key removed from `.env` right after the mainnet deploys

## Rehearsal on test networks (both must pass)
- [ ] Free test POL (Amoy) and test ETH (Base Sepolia) in the test wallet
- [ ] Contracts deployed and verified on Amoy and on Base Sepolia, fee 5% (`PLATFORM_FEE_BPS=500`)
- [ ] Site running with `NETWORKS=amoy,baseSepolia`; the switch shows both
- [ ] On EACH network: mint → list → buy from a second wallet → unlock → seller locked out → withdraw
- [ ] The same prompt can't be minted on the second network (duplicate check)
- [ ] WalletConnect QR works on a phone for both networks

## Legal and tax (US)
- [ ] Terms of service and privacy policy adapted for a US operator, reviewed, and published; URL set in `OPERATOR_TERMS_URL`
- [ ] Checked with a lawyer whether any money-transmitter or other licence applies (the contracts pay sellers directly; Vaulted never holds user funds)
- [ ] Tax setup: fee income is self-employment income; keep records of every fee withdrawal (USD value on the day received)
- [ ] Copyright/takedown contact in `OPERATOR_CONTACT`

## Security
- [ ] Contract security review done, or a recorded decision to launch small first (low price caps, watch closely)
- [ ] Fee recipient (`FEE_RECIPIENT`) is the live wallet; fee 5% (the contract maximum)

## Go-live (after Gate 0)
- [ ] Deploy and verify on Polygon and Base; commit `deployments/polygon.json` and `deployments/base.json`
- [ ] Render service from `render.live.yaml` (Starter plan), all secrets set
- [ ] vaultedprompt.com moved from the demo service to the live service; the demo moves to a subdomain (for example demo.vaultedprompt.com)
- [ ] `/api/config` shows both networks with `testnet: false`
- [ ] One small real purchase tested on each network
- [ ] vaultedprompt.com added to the Reown (WalletConnect) allowlist
