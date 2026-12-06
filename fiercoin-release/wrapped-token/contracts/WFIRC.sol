// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import "@openzeppelin/contracts/access/AccessControl.sol";

/// @title Wrapped FierCoin (WFIRC)
/// @notice Custodial 1:1 ERC-20 wrapper for the FierCoin (FIRC) native chain on Polygon.
///
///  Wrap:   Send FIRC to the custodian FierCoin address recorded in `custodianFiercoinAddr`.
///          The bridge backend watches the FierCoin node and calls `mint()` once ≥6 blocks confirm.
///
///  Unwrap: Call `burn(amount, destFiercoinAddr)` from your wallet (or via wrap.html).
///          The bridge listens for the `Unwrapped` event and sends FIRC to `destFiercoinAddr`.
contract WFIRC is ERC20, AccessControl {
    bytes32 public constant MINTER_ROLE = keccak256("MINTER_ROLE");

    /// FierCoin address where users send FIRC to wrap it.
    string public custodianFiercoinAddr;

    event Wrapped(
        address indexed evmAddr,
        string  fiercoinAddr,
        uint256 amount
    );

    event Unwrapped(
        address indexed evmAddr,
        string  fiercoinAddr,
        uint256 amount
    );

    constructor(
        address admin,
        address minter,
        string memory _custodianFiercoinAddr
    ) ERC20("Wrapped FierCoin", "WFIRC") {
        custodianFiercoinAddr = _custodianFiercoinAddr;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(MINTER_ROLE, minter);
    }

    /// @notice 8 decimals — matches FIRC's on-chain precision (1 FIRC = 1e8 satoshis).
    function decimals() public pure override returns (uint8) {
        return 8;
    }

    /// @notice Minted by the bridge when it confirms a FIRC deposit.
    /// @param to         EVM address to receive wFIERC.
    /// @param amount     Amount in satoshis (1 FIRC = 1e8).
    /// @param fromFirc   Source FierCoin address (for the event log).
    function mint(
        address to,
        uint256 amount,
        string calldata fromFirc
    ) external onlyRole(MINTER_ROLE) {
        _mint(to, amount);
        emit Wrapped(to, fromFirc, amount);
    }

    /// @notice Burns wFIERC; the bridge releases the matching FIRC to `destFiercoinAddr`.
    /// @param amount           Amount in satoshis to burn.
    /// @param destFiercoinAddr FierCoin bech32 address to receive the released FIRC.
    function burn(
        uint256 amount,
        string calldata destFiercoinAddr
    ) external {
        _burn(msg.sender, amount);
        emit Unwrapped(msg.sender, destFiercoinAddr, amount);
    }

    /// @notice Admin can update the custodian address if it needs to rotate.
    function setCustodianAddr(string calldata newAddr)
        external
        onlyRole(DEFAULT_ADMIN_ROLE)
    {
        custodianFiercoinAddr = newAddr;
    }
}
