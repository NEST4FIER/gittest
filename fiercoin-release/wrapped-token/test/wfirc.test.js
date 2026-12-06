const { expect } = require("chai");
const { ethers }  = require("hardhat");

describe("WFIRC", function () {
  let wfirc, admin, minter, user1, user2;
  const CUSTODIAN = "firc1qcustodiantestaddress00000000000000000";
  const MINTER_ROLE = ethers.keccak256(ethers.toUtf8Bytes("MINTER_ROLE"));

  beforeEach(async function () {
    [admin, minter, user1, user2] = await ethers.getSigners();
    const WFIRC = await ethers.getContractFactory("WFIRC");
    wfirc = await WFIRC.deploy(admin.address, minter.address, CUSTODIAN);
  });

  it("has correct metadata", async function () {
    expect(await wfirc.name()).to.equal("Wrapped FierCoin");
    expect(await wfirc.symbol()).to.equal("WFIRC");
    expect(await wfirc.decimals()).to.equal(8);
    expect(await wfirc.custodianFiercoinAddr()).to.equal(CUSTODIAN);
  });

  it("admin and minter roles are set", async function () {
    expect(await wfirc.hasRole(ethers.ZeroHash, admin.address)).to.be.true;
    expect(await wfirc.hasRole(MINTER_ROLE, minter.address)).to.be.true;
    expect(await wfirc.hasRole(MINTER_ROLE, user1.address)).to.be.false;
  });

  describe("mint()", function () {
    it("minter can mint and emits Wrapped", async function () {
      const amount   = 100_000_000n; // 1 FIRC
      const fromFirc = "firc1qsender00000000000000000000000000000";
      await expect(
        wfirc.connect(minter).mint(user1.address, amount, fromFirc)
      )
        .to.emit(wfirc, "Wrapped")
        .withArgs(user1.address, fromFirc, amount);

      expect(await wfirc.balanceOf(user1.address)).to.equal(amount);
      expect(await wfirc.totalSupply()).to.equal(amount);
    });

    it("non-minter cannot mint", async function () {
      await expect(
        wfirc.connect(user1).mint(user1.address, 1n, "firc1q...")
      ).to.be.revertedWithCustomError(wfirc, "AccessControlUnauthorizedAccount");
    });
  });

  describe("burn()", function () {
    beforeEach(async function () {
      await wfirc.connect(minter).mint(user1.address, 500_000_000n, "firc1q...");
    });

    it("user burns own tokens and emits Unwrapped", async function () {
      const amount = 200_000_000n;
      const dest   = "firc1qdestination00000000000000000000000000";
      await expect(
        wfirc.connect(user1).burn(amount, dest)
      )
        .to.emit(wfirc, "Unwrapped")
        .withArgs(user1.address, dest, amount);

      expect(await wfirc.balanceOf(user1.address)).to.equal(300_000_000n);
      expect(await wfirc.totalSupply()).to.equal(300_000_000n);
    });

    it("cannot burn more than balance", async function () {
      await expect(
        wfirc.connect(user1).burn(600_000_000n, "firc1q...")
      ).to.be.revertedWithCustomError(wfirc, "ERC20InsufficientBalance");
    });

    it("user2 cannot burn user1 tokens", async function () {
      await expect(
        wfirc.connect(user2).burn(1n, "firc1q...")
      ).to.be.revertedWithCustomError(wfirc, "ERC20InsufficientBalance");
    });
  });

  describe("admin", function () {
    it("admin can update custodian address", async function () {
      const newAddr = "firc1qnewcustodian0000000000000000000000000";
      await wfirc.connect(admin).setCustodianAddr(newAddr);
      expect(await wfirc.custodianFiercoinAddr()).to.equal(newAddr);
    });

    it("non-admin cannot update custodian address", async function () {
      await expect(
        wfirc.connect(user1).setCustodianAddr("firc1q...")
      ).to.be.revertedWithCustomError(wfirc, "AccessControlUnauthorizedAccount");
    });

    it("admin can grant minter role to new address", async function () {
      await wfirc.connect(admin).grantRole(MINTER_ROLE, user2.address);
      expect(await wfirc.hasRole(MINTER_ROLE, user2.address)).to.be.true;
      await wfirc.connect(user2).mint(user1.address, 1n, "firc1q...");
    });
  });
});
