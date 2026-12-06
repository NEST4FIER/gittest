// Deploy WFIRC to the network specified with --network.
// Required env vars:
//   DEPLOY_PRIVATE_KEY   – deployer / admin wallet private key (hex, no 0x prefix)
//   BRIDGE_EVM_ADDRESS   – EVM address that will receive MINTER_ROLE
//   CUSTODIAN_FIRC_ADDR  – FierCoin address users send FIRC to (e.g. firc1q...)
//
// Example:
//   DEPLOY_PRIVATE_KEY=abc... BRIDGE_EVM_ADDRESS=0x... CUSTODIAN_FIRC_ADDR=firc1q... \
//     npx hardhat run scripts/deploy.js --network mumbai

const hre = require("hardhat");

async function main() {
  const [deployer] = await hre.ethers.getSigners();
  console.log("Deploying with:", deployer.address);

  const bridge   = process.env.BRIDGE_EVM_ADDRESS;
  const custodian = process.env.CUSTODIAN_FIRC_ADDR;

  if (!bridge || !custodian) {
    throw new Error("Set BRIDGE_EVM_ADDRESS and CUSTODIAN_FIRC_ADDR");
  }

  const WFIRC = await hre.ethers.getContractFactory("WFIRC");
  const wfirc = await WFIRC.deploy(deployer.address, bridge, custodian);
  await wfirc.waitForDeployment();

  const addr = await wfirc.getAddress();
  console.log("WFIRC deployed to:", addr);
  console.log("Admin:    ", deployer.address);
  console.log("Minter:   ", bridge);
  console.log("Custodian:", custodian);
  console.log("\nAdd this to wrap.html and bridge.py:");
  console.log("  WFIRC_CONTRACT_ADDRESS =", addr);
}

main().catch(err => { console.error(err); process.exitCode = 1; });
