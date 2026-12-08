#!/usr/bin/env python3
# Copyright (c) 2026 The Chains developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""FastBlocks: the 24-hour rule's unanchored limit (PosParams::gap24_epoch; doc/ecash-sidechains.md, "The 24-hour rule").

eCash mainnet's rules scaled down on regtest (one-second slots, epochs of 20): the long-gap rule from epoch 0 with a limit
of 40 slots (8.4.1's 16 hours), the 24-hour rule from epoch GAP24 with a limit of 60 (24 hours), its leads left as they
were (100 s: the limit alone; the rise of the leads is feature_fastblocks_gap24_ramp.py's). Node 0 holds the three
validators' keys and bids for every mainchain block; nodes 1 and 2 observe, node 1 with the rule, node 2 without it (as
8.4.1). On mock time, a slot at a time:

  - before the rule's epoch, a node that takes the rule too early (node 0, from epoch 1) makes blocks of stake past 40
    slots without a mainchain block: nodes 1 and 2 refuse them (bad-pos-unanchored) and keep the chain to slot first + 39;
    node 0, its blocks taken back and the rule's epoch set right, rejoins and the mainchain starts the chain again;
  - from it, a silence of the mainchain: blocks of stake go on to slot first + 59 (node 1 follows), then stop (no anchor
    for too long); node 2 refuses the block of slot first + 40 (bad-pos-unanchored) and splits there;
  - the mainchain comes back: the chain is anchored and goes on; node 2 stays where it split.
"""

import os
import time

from feature_sidechain import ACTIVATION_PERIOD, SidechainTest
from test_framework.fastblocks import KEYS, REGTEST_GENESIS_TIME, SLOT, XONLY, assert_peg_balance
from test_framework.util import assert_equal, assert_greater_than, assert_greater_than_or_equal, rpc_port

EPOCH = 20
OLD_LIMIT = 40
NEW_LIMIT = 60
LEAD = 100
#: The rule's epoch: this many epochs after the mock clock starts (time for the test before it).
EPOCHS_BEFORE = 12


class FastBlocksGap24Test(SidechainTest):
    def set_test_params(self):
        self.num_nodes = 3
        self.setup_clean_chain = True
        self.main_rpc_port = rpc_port(self.num_nodes)
        self.side_args = [
            f"-sidechainslot={SLOT}",
            f"-mainchainrpcport={self.main_rpc_port}",
            "-mainchainrpcuser=main",
            "-mainchainrpcpassword=secret",
            "-mainchainrpcwallet=miner",
            f"-posvalidators={','.join(XONLY)}",
            f"-testposparam=slots_per_epoch@{EPOCH}",
            "-testposparam=gap_epoch@0",
            f"-testposparam=gap_max_unanchored_slots@{OLD_LIMIT}",
            f"-testposparam=gap_seed_lookahead_seconds@{LEAD}",
            f"-testposparam=gap_set_lead_seconds@{LEAD}",
        ]
        self.extra_args = [self.side_args] * self.num_nodes
        self.main_process = None
        self.rpc_timeout = 120

    def setup_network(self):
        self.start_mainchain()
        self.setup_nodes()
        self.connect_all()

    def connect_all(self):
        for a, b in ((0, 1), (1, 2), (0, 2)):
            self.connect_nodes(a, b)

    def rule_args(self, epoch):
        return [f"-testposparam=gap24_epoch@{epoch}", f"-testposparam=gap24_max_unanchored_slots@{NEW_LIMIT}",
                f"-testposparam=gap24_seed_lookahead_seconds@{LEAD}", f"-testposparam=gap24_set_lead_seconds@{LEAD}"]

    def validator_args(self, epoch):
        return self.side_args + self.rule_args(epoch) + [f"-validatorkeyfile={self.key_file}", "-validatoranchorbid=0.00001",
                                                         "-validatoranchorbidstrategy=fixed", f"-mocktime={self.now}"]

    def set_time(self, t):
        self.now = t
        self.main.setmocktime(t)
        for n in self.nodes:
            n.setmocktime(t)

    def slot(self):
        return self.now - REGTEST_GENESIS_TIME

    @staticmethod
    def stopped(node):
        return "too long" in node.getposinfo()["producer"]["error"]

    @staticmethod
    def tip_slot(node):
        return node.getblock(node.getbestblockhash()).get("slot", -1)

    def next_slot(self, followers):
        """The clock a slot on; node 0 makes its block of it (unless its blocks of stake stopped), and `followers` take it."""
        n0 = self.nodes[0]
        slot = self.slot() + 1
        self.set_time(REGTEST_GENESIS_TIME + slot)
        self.wait_until(lambda: n0.getstakinginfo()["lastslot"] == slot or self.stopped(n0), timeout=120)
        tip = n0.getbestblockhash()
        self.wait_until(lambda: all(f.getbestblockhash() == tip for f in followers), timeout=120)
        return slot

    def mine(self):
        """A mainchain block, with the anchorer's bid if one comes (a few seconds of real time)."""
        deadline = time.time() + 10
        while time.time() < deadline and not self.main.getrawmempool():
            time.sleep(0.1)
        self.mine_main()

    def anchored_run(self, followers, until_slot):
        """Slots on to `until_slot`, a mainchain block every third: anchors keep coming."""
        k = 0
        while self.slot() < until_slot:
            self.next_slot(followers)
            k += 1
            if k % 3 == 0:
                self.mine()

    def silence(self, followers):
        """No mainchain block until node 0's blocks of stake stop; the first unanchored slot."""
        n0 = self.nodes[0]
        self.wait_until(lambda: len(self.main.getrawmempool()) > 0, timeout=60)
        for _ in range(NEW_LIMIT + 20):
            if self.stopped(n0):
                break
            self.next_slot(followers)
        assert self.stopped(n0)
        # (A few slots more: none makes a block.)
        halted = n0.getbestblockhash()
        for _ in range(3):
            self.next_slot(followers)
        assert_equal(n0.getbestblockhash(), halted)
        return n0.getposinfo()["firstunanchoredslot"]

    def run_test(self):
        try:
            self.run_sidechain_test()
        finally:
            self.stop_mainchain()

    def run_sidechain_test(self):
        main = self.main
        n0, n1, n2 = self.nodes
        self.main_address = main.getnewaddress()

        self.log.info("Activate the slot; a deposit in a BMM block")
        self.mine_main(110)
        main.createsidechainproposal(SLOT, "FastBlocks", "Blocks of stake between merged mined blocks", "11" * 32, "22" * 20)
        self.mine_main(ACTIVATION_PERIOD + 1)
        main.createsidechaindeposit(SLOT, n0.getdepositaddress()["depositaddress"], 50)
        self.mine_main()
        block = n0.createbmmblock(n0.getnewaddress())
        main.createbmmrequest(SLOT, block["hash"], 0.001)
        self.mine_main()
        self.wait_until(lambda: all(n.getbestblockhash() == block["hash"] for n in self.nodes))
        self.key_file = os.path.join(self.options.tmpdir, "validators.key")
        with open(self.key_file, "w") as f:
            f.write("".join(key.hex() + "\n" for key in KEYS))

        # Mock time from here: the mainchain's clock first (mining many blocks put its times ahead).
        self.now = max(int(time.time()), main.getblock(main.getbestblockhash())["time"]) + 5
        gap24 = (self.now - REGTEST_GENESIS_TIME) // EPOCH + EPOCHS_BEFORE
        self.log.info(f"The rule from epoch {gap24} on node 1; node 0 takes it from epoch 1 (too early); node 2 never")
        self.restart_node(0, extra_args=self.validator_args(1))
        self.restart_node(1, extra_args=self.side_args + self.rule_args(gap24) + [f"-mocktime={self.now}"])
        self.restart_node(2, extra_args=self.side_args + [f"-mocktime={self.now}"])
        self.connect_all()
        self.set_time(self.now)
        assert_equal(n1.getposinfo()["gap24epoch"], gap24)
        assert_equal(n2.getposinfo()["gap24epoch"], -1)
        assert_equal(n1.getposinfo()["maxunanchoredslots"], OLD_LIMIT)
        assert_equal(n0.getposinfo()["maxunanchoredslots"], NEW_LIMIT)
        self.anchored_run(self.nodes[1:], self.slot() + 15)
        assert_greater_than(n0.getposinfo()["anchors"], 2)

        self.log.info("Before the rule's epoch: blocks of stake past the earlier limit are refused (bad-pos-unanchored)")
        with n1.assert_debug_log(["bad-pos-unanchored"]), n2.assert_debug_log(["bad-pos-unanchored"]):
            first = self.silence([])
        last = n0.getposinfo()["lastposslot"]
        self.log.info(f"  node 0 made blocks of stake to slot first + {last - first}; nodes 1 and 2 stopped at first + {self.tip_slot(n1) - first}")
        assert_greater_than(gap24 * EPOCH, last)
        assert_equal(last - first, NEW_LIMIT - 1)
        for n in (n1, n2):
            assert_equal(n.getposinfo()["firstunanchoredslot"], first)
            assert_equal(self.tip_slot(n), first + OLD_LIMIT - 1)
        assert_equal(n1.getbestblockhash(), n2.getbestblockhash())

        self.log.info("Node 0, its blocks past the limit taken back and the rule's epoch set right, rejoins; the mainchain starts the chain again")
        n0.invalidateblock(n0.getblockhash(n1.getblockcount() + 1))
        assert_equal(n0.getbestblockhash(), n1.getbestblockhash())
        self.restart_node(0, extra_args=self.validator_args(gap24))
        self.connect_nodes(0, 1)
        self.connect_nodes(0, 2)
        self.set_time(self.now)
        assert_equal(n0.getposinfo()["maxunanchoredslots"], OLD_LIMIT)
        halted = n0.getblockcount()
        for _ in range(60):
            if n0.getblockcount() > halted + 3 and len({n.getbestblockhash() for n in self.nodes}) == 1:
                break
            self.next_slot([])
            self.mine()
        self.wait_until(lambda: len({n.getbestblockhash() for n in self.nodes}) == 1, timeout=60)
        assert_greater_than(n0.getblockcount(), halted + 3)
        assert_peg_balance(main, self.nodes)

        self.log.info(f"Anchored, on to the rule's epoch {gap24}")
        self.anchored_run(self.nodes[1:], gap24 * EPOCH + 15)
        for n in (n0, n1):
            assert_equal(n.getposinfo()["maxunanchoredslots"], NEW_LIMIT)
        assert_equal(n2.getposinfo()["maxunanchoredslots"], OLD_LIMIT)
        assert_equal(len({n.getbestblockhash() for n in self.nodes}), 1)

        self.log.info("From it, a silence of the mainchain: blocks of stake go on to the rule's limit; node 2 splits at the earlier one")
        with n2.assert_debug_log(["bad-pos-unanchored"]):
            first = self.silence([n1])
        last = n0.getposinfo()["lastposslot"]
        self.log.info(f"  blocks of stake to slot first + {last - first}; node 2 at first + {self.tip_slot(n2) - first}")
        assert_greater_than_or_equal(first, gap24 * EPOCH)
        assert_equal(last - first, NEW_LIMIT - 1)
        assert_equal(n1.getbestblockhash(), n0.getbestblockhash())
        assert_equal(self.tip_slot(n2), first + OLD_LIMIT - 1)
        split = n2.getblockcount()
        assert_equal(n2.getbestblockhash(), n0.getblockhash(split))
        bad = n0.getblockhash(split + 1)
        assert_equal(n0.getblock(bad)["slot"], first + OLD_LIMIT)

        self.log.info("The mainchain comes back: the chain is anchored and goes on; node 2 stays where it split")
        halted = n0.getblockcount()
        anchors = n0.getposinfo()["anchors"]
        for _ in range(60):
            if n0.getblockcount() > halted + 5 and n0.getposinfo()["anchors"] > anchors:
                break
            self.next_slot([n1])
            self.mine()
        assert_greater_than(n0.getblockcount(), halted + 5)
        assert_greater_than(n0.getposinfo()["anchors"], anchors)
        self.wait_until(lambda: n1.getbestblockhash() == n0.getbestblockhash(), timeout=60)
        assert_equal(n2.getblockcount(), split)
        assert_peg_balance(main, [n0, n1])


if __name__ == '__main__':
    FastBlocksGap24Test(__file__).main()
