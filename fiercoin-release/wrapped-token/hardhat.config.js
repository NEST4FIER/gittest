require("@nomicfoundation/hardhat-toolbox");

/** @type import('hardhat/config').HardhatUserConfig */
module.exports = {
  solidity: {
    version: "0.8.20",
    settings: { optimizer: { enabled: true, runs: 200 } }
  },
  networks: {
    hardhat: {},

    // Polygon mainnet (chain ID 137)
    polygon: {
      url:      process.env.POLYGON_RPC_URL || "https://polygon-rpc.com",
      chainId:  137,
      accounts: process.env.DEPLOY_PRIVATE_KEY ? [process.env.DEPLOY_PRIVATE_KEY] : []
    },

    // Polygon Mumbai testnet (chain ID 80001)
    mumbai: {
      url:      process.env.MUMBAI_RPC_URL || "https://rpc-mumbai.maticvigil.com",
      chainId:  80001,
      accounts: process.env.DEPLOY_PRIVATE_KEY ? [process.env.DEPLOY_PRIVATE_KEY] : []
    }
  }
};
