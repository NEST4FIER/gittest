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
import sys
import unittest

import basicswap.config as cfg
from basicswap.basicswap import (
    Coins,
)
from basicswap.bin.run import startDaemon
from basicswap.contrib.rpcauth import generate_salt, password_to_hmac
from tests.basicswap.util.common import (
    stopDaemons,
    waitForRPC,
    make_rpc_func,
)

from tests.basicswap.test_btc_xmr import BasicSwapTest, test_delay_event
from tests.basicswap.test_xmr import NUM_NODES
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


def prepareFIRCDataDir(datadir, nodeId, conf_file="fiercoin.conf"):
    node_dir = os.path.join(datadir, "firc_" + str(nodeId))
    if not os.path.exists(node_dir):
        os.makedirs(node_dir)
    filePath = os.path.join(node_dir, conf_file)

    with open(filePath, "w+") as fp:
        fp.write("regtest=1\n")
        fp.write("[regtest]\n")

        fp.write("port=" + str(FIRC_BASE_PORT + nodeId) + "\n")
        fp.write("rpcport=" + str(FIRC_BASE_RPC_PORT + nodeId) + "\n")
        salt = generate_salt(16)
        fp.write(
            "rpcauth={}:{}${}\n".format(
                "test" + str(nodeId),
                salt,
                password_to_hmac(salt, "test_pass" + str(nodeId)),
            )
        )

        fp.write("daemon=0\n")
        fp.write("printtoconsole=0\n")
        fp.write("server=1\n")
        fp.write("discover=0\n")
        fp.write("listenonion=0\n")
        fp.write("bind=127.0.0.1\n")
        fp.write("debug=1\n")
        fp.write("debugexclude=libevent\n")
        fp.write("upnp=0\n")

        fp.write("fallbackfee=0.01\n")
        fp.write("acceptnonstdtxn=0\n")
        fp.write("changetype=bech32\n")
        # MWEB is never active on FierCoin mainnet, keep regtest the same.
        fp.write("vbparams=mweb:-2:0\n")

        for i in range(0, NUM_NODES):
            if nodeId == i:
                continue
            fp.write("addnode=127.0.0.1:{}\n".format(FIRC_BASE_PORT + i))


class TestFIRC(BasicSwapTest):
    __test__ = True
    test_coin = Coins.FIRC
    test_coin_from = Coins.FIRC
    firc_daemons = []
    start_ltc_nodes = False
    start_xmr_nodes = False
    base_rpc_port = FIRC_BASE_RPC_PORT
    firc_addr = None
    max_fee: int = 200000
    test_fee_rate: int = 100000  # sats/kvB

    def mineBlock(self, num_blocks: int = 1) -> None:
        self.callnoderpc("generatetoaddress", [num_blocks, self.firc_addr])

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
            prepareFIRCDataDir(cfg.TEST_DATADIRS, i)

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
        }

    @classmethod
    def prepareExtraCoins(cls):
        ci0 = cls.swap_clients[0].ci(cls.test_coin)
        if not cls.restore_instance:
            for sc in cls.swap_clients:
                ci = sc.ci(cls.test_coin)
                ci.initialiseWallet(ci.getNewRandomKey())
            cls.firc_addr = ci0.rpc_wallet("getnewaddress", ["mining_addr", "bech32"])
        else:
            addrs = ci0.rpc_wallet("getaddressesbylabel", ["mining_addr"])
            cls.firc_addr = list(addrs.keys())[0]

        # Past CSV (432), BIP66 (1251) and CLTV (1351) on regtest
        num_blocks: int = 1400
        if ci0.rpc("getblockcount") < num_blocks:
            logging.info(f"Mining {num_blocks} FierCoin blocks to {cls.firc_addr}")
            ci0.rpc("generatetoaddress", [num_blocks, cls.firc_addr])
        logging.info("FIRC blocks: {}".format(ci0.rpc("getblockcount")))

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

    # Secret-hash (HTLC) swaps with Bitcoin
    def test_08_sh_btc_coin(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_success_path(self, Coins.BTC, self.test_coin)

    def test_09_sh_coin_btc(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        run_test_success_path(self, self.test_coin, Coins.BTC)

    # Adaptor-signature swaps
    def test_10_full_swap_coin_btc(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        self.do_test_01_full_swap(self.test_coin, Coins.BTC)

    def test_11_full_swap_btc_coin(self):
        self.prepare_balance(self.test_coin, 200.0, 1801, 1800)
        self.do_test_01_full_swap(Coins.BTC, self.test_coin)


if __name__ == "__main__":
    unittest.main()
