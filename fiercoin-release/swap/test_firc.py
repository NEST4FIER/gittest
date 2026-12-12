#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""
FierCoin (FIRC) swap tests.

basicswap]$ FIERCOIN_BINDIR=/path/to/fiercoin/bin \
    pytest tests/basicswap/extended/test_firc.py

"""

import logging
import os
import random
import sys
import unittest

import basicswap.config as cfg
from basicswap.basicswap import (
    Coins,
)
from basicswap.bin.run import startDaemon
from tests.basicswap.util.common import (
    prepareDataDir,
    stopDaemons,
    waitForRPC,
    make_rpc_func,
)

from tests.basicswap.test_btc_xmr import BasicSwapTest, test_delay_event
from tests.basicswap.extended.test_dcr import (
    run_test_success_path,
    run_test_bad_ptx,
    run_test_itx_refund,
)

logger = logging.getLogger("BSX Tests")

if not len(logger.handlers):
    logger.addHandler(logging.StreamHandler(sys.stdout))


FIERCOIN_BINDIR = os.path.expanduser(
    os.getenv("FIERCOIN_BINDIR", os.path.join(cfg.DEFAULT_TEST_BINDIR, "fiercoin"))
)
FIERCOIND = os.getenv("FIERCOIND", "fiercoind" + cfg.bin_suffix)

FIRC_BASE_PORT = 8236
FIRC_BASE_RPC_PORT = 8246


class TestFIRC(BasicSwapTest):
    __test__ = True
    test_coin = Coins.FIRC
    test_coin_from = Coins.FIRC
    firc_daemons = []
    start_ltc_nodes = False
    start_xmr_nodes = True
    base_rpc_port = FIRC_BASE_RPC_PORT
    firc_addr = None
    max_fee: int = 200000
    test_fee_rate: int = 100000  # sats/kvB

    def mineBlock(self, num_blocks: int = 1) -> None:
        if self.firc_addr is None:
            logging.info("FIRC mining paused")
        else:
            self.callnoderpc("generatetoaddress", [num_blocks, self.firc_addr])

    def getMiningAddr(self):
        return self.firc_addr

    def pauseMining(self):
        logging.info(f"Pausing FIRC mining to {self.firc_addr}")
        self.old_firc_addr: str = self.__class__.firc_addr
        self.__class__.firc_addr = None

    def continueMining(self):
        logging.info(f"Resuming FIRC mining to {self.old_firc_addr}")
        self.__class__.firc_addr = self.old_firc_addr

    def check_softfork_active(self, feature_name):
        # Litecoin Core 0.21 has no getdeploymentinfo
        chain_info = self.callnoderpc("getblockchaininfo")
        assert chain_info["softforks"][feature_name]["active"] is True

    @classmethod
    def tearDownClass(cls):
        logging.info("Finalising FierCoin Test")
        stopDaemons(cls.firc_daemons)
        cls.firc_daemons.clear()

        super(TestFIRC, cls).tearDownClass()

    @classmethod
    def coins_loop(cls):
        super(TestFIRC, cls).coins_loop()
        ci0 = cls.swap_clients[0].ci(cls.test_coin)
        try:
            if cls.firc_addr is not None:
                ci0.rpc_wallet("generatetoaddress", [1, cls.firc_addr])
        except Exception as e:
            logging.warning(f"coins_loop generate {e}")

    @classmethod
    def prepareExtraDataDir(cls, i: int) -> None:
        if not cls.restore_instance:
            prepareDataDir(
                cfg.TEST_DATADIRS,
                i,
                "fiercoin.conf",
                "firc_",
                base_p2p_port=FIRC_BASE_PORT,
                base_rpc_port=FIRC_BASE_RPC_PORT,
                extra_opts=[
                    "changetype=bech32",
                    "upnp=0",
                    # MWEB is never active on FierCoin mainnet, keep regtest the same.
                    "vbparams=mweb:-2:0",
                ],
            )

        cls.firc_daemons.append(
            startDaemon(
                os.path.join(cfg.TEST_DATADIRS, "firc_" + str(i)),
                FIERCOIN_BINDIR,
                FIERCOIND,
            )
        )
        logging.info("Started {} {}".format(FIERCOIND, cls.firc_daemons[-1].handle.pid))

        firc_rpc = make_rpc_func(i, base_rpc_port=FIRC_BASE_RPC_PORT)
        waitForRPC(
            firc_rpc,
            test_delay_event,
            rpc_command="getnetworkinfo",
            max_tries=12,
        )
        waitForRPC(firc_rpc, test_delay_event, rpc_command="getblockchaininfo")
        if len(firc_rpc("listwallets")) < 1:
            firc_rpc("createwallet", ["bsx_wallet"])

    @classmethod
    def addPIDInfo(cls, sc, i):
        sc.setDaemon(Coins.FIRC, cls.firc_daemons[i])

    @classmethod
    def addCoinSettings(cls, settings, datadir, node_id):
        settings["chainclients"]["fiercoin"] = {
            "connection_type": "rpc",
            "manage_daemon": False,
            "rpcport": FIRC_BASE_RPC_PORT + node_id,
            "rpcuser": "test" + str(node_id),
            "rpcpassword": "test_pass" + str(node_id),
            "datadir": os.path.join(datadir, "firc_" + str(node_id)),
            "bindir": FIERCOIN_BINDIR,
            "use_csv": True,
            "use_segwit": True,
            "blocks_confirmed": 1,
            "core_version_group": 20,
            "wallet_name": "bsx_wallet",
            # Fixed fee rate, as in the default config.  Without it
            # estimatesmartfee can briefly return the test nodes' fallbackfee
            # (0.01) on node 0 after the wallet tests.  It is cached, and the
            # other nodes then refuse to bid on node 0's offers.
            "override_feerate": 0.0001,
        }

    @classmethod
    def prepareExtraCoins(cls):
        ci0 = cls.swap_clients[0].ci(cls.test_coin)
        # Send future block rewards to nowhere (a random address), so wallet amounts stay constant
        void_addr: str = ci0.pubkey_to_segwit_address(cls.getRandomPubkey())
        if not cls.restore_instance:
            for sc in cls.swap_clients:
                ci = sc.ci(cls.test_coin)
                ci.initialiseWallet(ci.getNewRandomKey())

            num_blocks: int = 400
            mining_addr = ci0.rpc_wallet("getnewaddress", ["mining_addr", "bech32"])
            logging.info(f"Mining {num_blocks} FierCoin blocks to {mining_addr}")
            ci0.rpc("generatetoaddress", [num_blocks, mining_addr])

            ci1 = cls.swap_clients[1].ci(cls.test_coin)
            addr1 = ci1.rpc_wallet("getnewaddress", ["initial addr", "bech32"])
            for i in range(5):
                ci0.rpc_wallet("sendtoaddress", [addr1, 100])

            # Past CSV (432), BIP66 (1251) and CLTV (1351) on regtest.
            # Mined to the void address as the regtest reward halves every 150
            # blocks and would fill the wallet with tiny outputs.
            num_blocks = 1100
            logging.info(f"Mining {num_blocks} FierCoin blocks to {void_addr}")
            ci0.rpc("generatetoaddress", [num_blocks, void_addr])
        cls.firc_addr = void_addr
        logging.info("FIRC blocks: {}".format(ci0.rpc("getblockcount")))

    def test_001_nested_segwit(self):
        # As for Litecoin
        self.skipTest("Needs the newer decoderawtransaction format")

    def test_002_native_segwit(self):
        logging.info(f"---------- Test {self.test_coin_from.name} native segwit")

        ci = self.swap_clients[0].ci(self.test_coin_from)
        addr_segwit = ci.rpc_wallet("getnewaddress", ["segwit test", "bech32"])
        addr_info = ci.rpc_wallet("getaddressinfo", [addr_segwit])
        assert addr_info["iswitness"] is True

        txid = ci.rpc_wallet("sendtoaddress", [addr_segwit, 1.0])
        assert len(txid) == 64
        tx_wallet = ci.rpc_wallet("gettransaction", [txid])["hex"]
        tx = ci.rpc("decoderawtransaction", [tx_wallet])

        self.mineBlock()
        ro = ci.rpc("scantxoutset", ["start", ["addr({})".format(addr_segwit)]])
        assert len(ro["unspents"]) == 1
        assert ro["unspents"][0]["txid"] == txid

        prevout_n = -1
        for txo in tx["vout"]:
            if addr_segwit in txo["scriptPubKey"]["addresses"]:
                prevout_n = txo["n"]
                break
        assert prevout_n > -1

        tx_funded = ci.rpc(
            "createrawtransaction",
            [[{"txid": txid, "vout": prevout_n}], {addr_segwit: 0.99}],
        )
        tx_signed = ci.rpc_wallet("signrawtransactionwithwallet", [tx_funded])["hex"]
        tx_funded_decoded = ci.rpc("decoderawtransaction", [tx_funded])
        tx_signed_decoded = ci.rpc("decoderawtransaction", [tx_signed])
        assert tx_funded_decoded["txid"] == tx_signed_decoded["txid"]

    def test_007_hdwallet(self):
        logging.info(f"---------- Test {self.test_coin_from.name} hdwallet")

        test_seed = "8e54a313e6df8918df6d758fafdbf127a115175fdd2238d0e908dd8093c9ac3b"
        test_wif = (
            self.swap_clients[0]
            .ci(self.test_coin_from)
            .encodeKey(bytes.fromhex(test_seed))
        )
        new_wallet_name = random.randbytes(10).hex()
        self.callnoderpc("createwallet", [new_wallet_name])
        self.callnoderpc("sethdseed", [True, test_wif], wallet=new_wallet_name)
        addr = self.callnoderpc(
            "getnewaddress", ["add test", "bech32"], wallet=new_wallet_name
        )
        self.callnoderpc("unloadwallet", [new_wallet_name])
        assert addr == "rfirc1qps7hnjd866e9ynxadgseprkc2l56m00dx5grh3"

    def test_013_descriptor_wallet(self):
        self.skipTest("Litecoin Core 0.21 can't create descriptor wallets")

    def test_11_fee_validation(self):
        # The minimum relay fee is 1000 sats/kvB, as for Litecoin
        self.skipTest("Expects Bitcoin Core's 100 sats/kvB minimum relay fee")

    # Secret-hash (HTLC) swaps with Particl
    def test_02_sh_part_coin(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_success_path(self, Coins.PART, self.test_coin)

    def test_03_sh_coin_part(self):
        run_test_success_path(self, self.test_coin, Coins.PART)

    def test_04_sh_part_coin_bad_ptx(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_bad_ptx(self, Coins.PART, self.test_coin)

    def test_05_sh_coin_part_bad_ptx(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_bad_ptx(self, self.test_coin, Coins.PART)

    def test_06_sh_part_coin_itx_refund(self):
        run_test_itx_refund(self, Coins.PART, self.test_coin)

    def test_07_sh_coin_part_itx_refund(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_itx_refund(self, self.test_coin, Coins.PART)

    # Adaptor-signature swaps with Bitcoin
    def test_01_f_full_swap_to_btc(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        self.do_test_01_full_swap(self.test_coin, Coins.BTC)

    def test_01_g_full_swap_from_btc(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        self.do_test_01_full_swap(Coins.BTC, self.test_coin)


if __name__ == "__main__":
    unittest.main()
