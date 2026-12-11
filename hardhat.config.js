require("@nomicfoundation/hardhat-toolbox");
require("dotenv").config();

const {
  SEPOLIA_RPC_URL, AMOY_RPC_URL, POLYGON_RPC_URL, BASE_SEPOLIA_RPC_URL, BASE_RPC_URL,
  DEPLOYER_PRIVATE_KEY, ETHERSCAN_API_KEY,
} = process.env;

// Adds a network only when its RPC URL and a deployer key are set in .env.
const net = (url, chainId) => (url && DEPLOYER_PRIVATE_KEY ? { url, accounts: [DEPLOYER_PRIVATE_KEY], chainId } : undefined);
// localhost2 (a second local node with HARDHAT_CHAIN_ID=31338) is only for the two-network local test.
const networks = {
  hardhat: { chainId: Number(process.env.HARDHAT_CHAIN_ID || 31337) },
  localhost: { url: "http://127.0.0.1:8545" },
  localhost2: { url: "http://127.0.0.1:8546", chainId: 31338 },
};
for (const [name, cfg] of Object.entries({
  sepolia: net(SEPOLIA_RPC_URL, 11155111), // Ethereum test network (portfolio demo)
  amoy: net(AMOY_RPC_URL, 80002), // Polygon test network: rehearse here first
  polygon: net(POLYGON_RPC_URL, 137), // Polygon mainnet: REAL money
  baseSepolia: net(BASE_SEPOLIA_RPC_URL, 84532), // Base test network: rehearse here first
  base: net(BASE_RPC_URL, 8453), // Base mainnet: REAL money
})) if (cfg) networks[name] = cfg;
// Polygon networks reject low tips (Amoy wants ~30 gwei): GAS_PRICE_GWEI=60 sets a fixed price.
if (process.env.GAS_PRICE_GWEI) {
  for (const n of ["amoy", "polygon"]) if (networks[n]) networks[n].gasPrice = Math.round(Number(process.env.GAS_PRICE_GWEI) * 1e9);
}

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: {
    version: "0.8.24",
    settings: { optimizer: { enabled: true, runs: 200 }, evmVersion: "cancun" },
  },
  networks,
  // One Etherscan API v2 key works for Etherscan, Polygonscan and Basescan.
  etherscan: { apiKey: ETHERSCAN_API_KEY || "" },
};
