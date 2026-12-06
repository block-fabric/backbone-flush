#!/usr/bin/env python3
# Copyright (c) 2026 The Chains developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""A bid that waits long for its mainchain block names the chain's newest block again (8.4.2, -validatoranchorbidrefresh).

On eCash mainnet a mainchain block came 12 hours after the one before (2026-12-06): the bids made after the first named
the block of their time, and the anchor the second carried anchored that block, 12 hours old; the chain's unanchored run
counts from the block an anchor anchors, so the chain halted a few hours later. Three genesis validators, 15-second slots
on mock time, as feature_fastblocks_idle.py, their anchorers bidding a fixed amount:

  - no mainchain block for a while: once the bid in the mainchain's mempool is older than the refresh age, it is made
    again, a little higher, its ticket naming a newer block of the chain;
  - the mainchain block that then comes anchors that newer block, not the one of the first bid;
  - with the refresh off (0), the bid waits unchanged.
"""

import os
import time

from feature_fastblocks_idle import FastBlocksIdleTest, SLOT_SECONDS
from feature_sidechain import ACTIVATION_PERIOD
from test_framework.fastblocks import KEYS, REGTEST_GENESIS_TIME, SLOT
from test_framework.util import assert_equal, assert_greater_than

REFRESH = 60


class FastBlocksAnchorRefreshTest(FastBlocksIdleTest):
    def set_test_params(self):
        super().set_test_params()

    def run_test(self):
        super().run_test()

    def validator_args(self, i):
        return super().validator_args(i) + [f"-validatoranchorbidrefresh={REFRESH}"]

    def setup_chain_and_validators(self):
        """As feature_fastblocks_idle.py: the slot activated, a deposit in a BMM block, the validators on mock time."""
        main = self.main
        self.main_address = main.getnewaddress()
        self.mine_main(110)
        main.createsidechainproposal(SLOT, "FastBlocks", "Blocks of stake between merged mined blocks", "11" * 32, "22" * 20)
        self.mine_main(ACTIVATION_PERIOD + 1)
        n0 = self.nodes[0]
        main.createsidechaindeposit(SLOT, n0.getdepositaddress()["depositaddress"], 50)
        self.mine_main()
        block = n0.createbmmblock(n0.getnewaddress())
        main.createbmmrequest(SLOT, block["hash"], 0.001)
        self.mine_main()
        self.wait_until(lambda: all(n.getbestblockhash() == block["hash"] for n in self.nodes))
        self.key_files = []
        for i, key in enumerate(KEYS):
            path = os.path.join(self.options.tmpdir, f"validator{i}.key")
            with open(path, "w") as f:
                f.write(key.hex() + "\n")
            self.key_files.append(path)
        start = max(int(time.time()), main.getblock(main.getbestblockhash())["time"]) + 5
        self.now = start - start % SLOT_SECONDS
        for i in range(3):
            self.restart_node(i, extra_args=self.validator_args(i) + [f"-mocktime={self.now}"])
        self.connect_all()
        self.set_time(self.now)

    def run_sidechain_test(self):
        self.setup_chain_and_validators()
        n0 = self.nodes[0]

        self.log.info("A mainchain block: the anchorers bid for the next one")
        for _ in range(3):
            self.next_slot(settle=1)
        assert self.mine()
        assert self.bid_waiting()
        first = self.waiting_ticket()
        first_height = n0.getblockheader(first["anchored"])["height"]

        self.log.info("No mainchain block for longer than the refresh age: the bid names a newer block")
        for _ in range(REFRESH // 15 + 4):
            self.next_slot(settle=1)
        self.wait_until(lambda: self.waiting_ticket()["anchored"] != first["anchored"], timeout=60)
        second = self.waiting_ticket()
        assert_greater_than(n0.getblockheader(second["anchored"])["height"], first_height)
        assert len(self.main.getrawmempool()) >= 1
        assert any(any("made again for the tip" in line for line in open(n.debug_log_path, encoding="utf-8")) for n in self.nodes)

        self.log.info("The mainchain block that comes anchors the newer block")
        self.set_time(self.now + 1)
        self.mine_main()
        mainheight = self.main.getblockcount()
        # (Acknowledged by a leader of a later slot: then it is an anchor.)
        for _ in range(4):
            self.next_slot(settle=1)
            if n0.getanchorinfo()["recent"][0]["mainheight"] == mainheight:
                break
        assert_equal(n0.getanchorinfo()["recent"][0]["mainheight"], mainheight)
        landed = n0.getanchorinfo()["recent"][0]
        assert_greater_than(n0.getblockheader(landed["anchored"])["height"], first_height)

        self.log.info("With the refresh off, a waiting bid stays as it was")
        for i in range(3):
            self.restart_node(i, extra_args=super().validator_args(i) + ["-validatoranchorbidrefresh=0", f"-mocktime={self.now}"])
        self.connect_all()
        for _ in range(3):
            self.next_slot(settle=1)
        assert self.mine()
        assert self.bid_waiting()
        before = self.waiting_ticket()
        for _ in range(REFRESH // 15 + 4):
            self.next_slot(settle=1)
        time.sleep(3)
        assert_equal(self.waiting_ticket()["anchored"], before["anchored"])

    def waiting_ticket(self):
        """The newest ticket among the validators' own bids for the next mainchain block: the one their request commits to."""
        mainheight = self.main.getblockcount() + 1
        tickets = []
        for n in self.nodes:
            info = n.getanchorinfo()
            for bid in info["bid"]["history"]:
                if bid.get("mainheight") == mainheight and bid.get("status") == "pending":
                    for t in info["tickets"]:
                        if t["hash"] == bid["ticket"]:
                            tickets.append((bid.get("time", 0), t))
        assert tickets, "no pending bid for the next mainchain block"
        return max(tickets, key=lambda x: x[0])[1]


if __name__ == "__main__":
    FastBlocksAnchorRefreshTest(__file__).main()
