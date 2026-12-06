# Wrapped FierCoin (wFIERC)

A custodial 1:1 ERC-20 token on Polygon backed by native FierCoin (FIRC).  
Similar in design to WBTC: a single custodian (you) holds the locked FIRC and a bridge service mints/burns the ERC-20 on demand.

---

## Architecture

```
WRAP  (FIRC → wFIERC)
  User sends FIRC to custodian address
        │
  Bridge polls fiercoind listreceivedbyaddress
        │  ≥6 confirmations
  Bridge calls WFIRC.mint(evmAddr, amount) on Polygon
        │
  wFIERC arrives in MetaMask

UNWRAP (wFIERC → FIRC)
  User calls WFIRC.burn(amount, fiercoinAddr) on Polygon
        │
  Unwrapped event emitted
        │
  Bridge polls Polygon logs
        │
  Bridge calls fiercoind sendtoaddress fiercoinAddr amount
        │
  FIRC arrives in native wallet
```

---

## Repository Layout

```
wrapped-token/
  contracts/
    WFIRC.sol          # ERC-20 + AccessControl (OpenZeppelin 5.x)
  scripts/
    deploy.js          # Hardhat deploy script
  test/
    wfirc.test.js      # 10 unit tests (all passing)
  bridge/
    bridge.py          # Python bridge service
    requirements.txt
  hardhat.config.js
  package.json
  README.md            # this file
```

---

## Smart Contract

**`contracts/WFIRC.sol`**

| Item | Value |
|------|-------|
| Name | Wrapped FierCoin |
| Symbol | WFIRC |
| Decimals | 8 (matches native FIRC) |
| Network | Polygon mainnet (chain ID 137) |
| Standard | ERC-20 + OpenZeppelin AccessControl |

### Roles

| Role | Holder | Purpose |
|------|--------|---------|
| `DEFAULT_ADMIN_ROLE` | deployer (you) | Grant/revoke roles, change custodian address |
| `MINTER_ROLE` | bridge EVM wallet | Call `mint()` |

### Key Functions

```solidity
// Bridge only: mint wFIERC after FIRC deposit is confirmed
function mint(address to, uint256 amount, string calldata fromFirc)
    external onlyRole(MINTER_ROLE);

// Anyone: burn their own wFIERC; triggers FIRC release
function burn(uint256 amount, string calldata destFiercoinAddr) external;

// Admin: update custodian FierCoin address (informational)
function setCustodianAddr(string calldata newAddr)
    external onlyRole(DEFAULT_ADMIN_ROLE);
```

### Events

```solidity
event Wrapped(address indexed evmAddr, string fiercoinAddr, uint256 amount);
event Unwrapped(address indexed evmAddr, string fiercoinAddr, uint256 amount);
```

---

## Setup

### 1. Prerequisites

- Node.js 18+, npm
- Python 3.10+
- A deployed FierCoin node (fiercoind) with RPC enabled
- An EVM wallet with ≈1 MATIC for gas

### 2. Install Hardhat dependencies

```bash
cd fiercoin-release/wrapped-token
npm install
```

### 3. Run unit tests (local Hardhat node)

```bash
npx hardhat test
# 10 passing
```

### 4. Deploy to Polygon mainnet

```bash
export DEPLOY_PRIVATE_KEY=0x<your_deployer_key>
export BRIDGE_EVM_ADDRESS=0x<bridge_minter_wallet>
export CUSTODIAN_FIRC_ADDR=<fiercoin_custodian_address>
export POLYGON_RPC_URL=https://polygon-rpc.com   # or Alchemy/QuickNode

npx hardhat run scripts/deploy.js --network polygon
# Prints: WFIRC deployed to: 0x...
```

> Save the printed contract address — you need it for the bridge and explorer.

### 5. Install bridge dependencies

```bash
cd bridge
pip install -r requirements.txt
```

### 6. Run the bridge

```bash
export CUSTODIAN_FIRC_ADDR=<fiercoin_custodian_address>
export WFIRC_CONTRACT_ADDRESS=0x<deployed_above>
export BRIDGE_EVM_KEY=0x<bridge_minter_private_key>
export FIERCOIN_RPC_URL=http://127.0.0.1:29332
export FIERCOIN_RPC_USER=fiercoin
export FIERCOIN_RPC_PASS=<rpcpassword_from_fiercoin.conf>
# Optional:
# export POLYGON_RPC_URL=https://polygon-rpc.com
# export CONFIRM_MIN=6
# export POLL_INTERVAL=30

python3 bridge.py
```

#### Dry-run (no transactions)

```bash
python3 bridge.py --dry-run
```

### 7. Configure the explorer

Add to your server's environment (or systemd unit):

```
WFIRC_CONTRACT_ADDRESS=0x...
CUSTODIAN_FIRC_ADDR=<fiercoin_custodian_address>
POLYGON_RPC_URL=https://polygon-rpc.com
```

The explorer exposes:

| Endpoint | Description |
|----------|-------------|
| `GET /api/wrap/custodian` | Returns contract address + custodian FIRC address |
| `GET /api/wrap/supply` | Returns wFIERC total supply (cached 60 s) |
| `POST /api/wrap/pending` | Registers `{txid, evm_address}` for the bridge |

---

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `CUSTODIAN_FIRC_ADDR` | Yes | — | FierCoin address users send FIRC to |
| `WFIRC_CONTRACT_ADDRESS` | Yes | — | Deployed WFIRC address on Polygon |
| `BRIDGE_EVM_KEY` | Yes (bridge) | — | Hex private key for the bridge's EVM wallet |
| `POLYGON_RPC_URL` | No | `https://polygon-rpc.com` | Polygon JSON-RPC endpoint |
| `FIERCOIN_RPC_URL` | No | `http://127.0.0.1:29332` | fiercoind RPC URL |
| `FIERCOIN_RPC_USER` | No | `fiercoin` | fiercoind RPC username |
| `FIERCOIN_RPC_PASS` | No | — | fiercoind RPC password |
| `CONFIRM_MIN` | No | `6` | Confirmations before minting |
| `POLL_INTERVAL` | No | `30` | Seconds between bridge polls |
| `STATE_FILE` | No | `bridge-state.json` | Bridge state persistence file |
| `PENDING_FILE` | No | `wrap-pending.json` | Txid→EVM address map (written by explorer) |

---

## Security Notes

- **Never commit `BRIDGE_EVM_KEY`** — load it from an env var or secrets manager only.
- The bridge wallet needs only MINTER_ROLE; it never holds user funds.
- The custodian FierCoin wallet holds all locked FIRC — back it up and keep it offline when not in use.
- This is a **centralised, custodial** bridge. Users trust the operator not to abscond with locked FIRC.

---

## Systemd Example

```ini
[Unit]
Description=wFIERC Bridge
After=fiercoin.service

[Service]
User=fiercoin
EnvironmentFile=/etc/fiercoin/bridge.env
ExecStart=/usr/bin/python3 /opt/fiercoin/wrapped-token/bridge/bridge.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Create `/etc/fiercoin/bridge.env` (mode 600) with the env vars above.
