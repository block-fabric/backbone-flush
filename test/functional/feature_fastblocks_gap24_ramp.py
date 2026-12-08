#!/usr/bin/env python3
# Copyright (c) 2026 The Chains developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""FastBlocks: the 24-hour rule with its leads (PosParams::gap24_epoch, PosParams::Ramp; doc/ecash-sidechains.md, "The
24-hour rule"), as on eCash mainnet scaled down on regtest.

One-second slots, epochs of 20: the long-gap rule from epoch 0 with a limit of 40 slots and leads of 100 s (8.4.1's 16 hours
and 32 hours), the 24-hour rule from epoch GAP24 with a limit of 60 and leads of 160 s (24 hours, 48 hours), the leads rising
by an epoch (20 s) an epoch. Node 0 holds the three validators' keys and bids for every mainchain block; node 1 observes
with the rule, node 2 without it (as 8.4.1). On mock time, a slot at a time:

  - anchored, through the rule's epoch and the rise: every epoch has its seed and its set (the same validators), the
    leads are 100, 120, 140, 160 s from the rule's epoch on, and blocks of stake go on in every slot;
  - node 2 follows through the rule's epoch (its seed's time is the same) and splits in the next one, whose seed it takes
    20 s later (bad-pos-sig: another leader);
  - with the leads at 160 s, a silence of the mainchain: blocks of stake go on to the rule's limit, 60 slots, and stop
    for want of an anchor, never of a seed; the mainchain comes back and the chain goes on.
"""

import os
import time

from feature_sidechain import ACTIVATION_PERIOD, SidechainTest
from test_framework.fastblocks import KEYS, REGTEST_GENESIS_TIME, SLOT, XONLY, assert_peg_balance
from test_framework.util import assert_equal, assert_greater_than, assert_greater_than_or_equal, rpc_port

EPOCH = 20
OLD_LIMIT = 40
NEW_LIMIT = 60
OLD_LEAD = 100
NEW_LEAD = 160
EPOCHS_BEFORE = 4


class FastBlocksGap24RampTest(SidechainTest):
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
            f"-testposparam=gap_seed_lookahead_seconds@{OLD_LEAD}",
            f"-testposparam=gap_set_lead_seconds@{OLD_LEAD}",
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
                f"-testposparam=gap24_seed_lookahead_seconds@{NEW_LEAD}", f"-testposparam=gap24_set_lead_seconds@{NEW_LEAD}"]

    def set_time(self, t):
        self.now = t
        self.main.setmocktime(t)
        for n in self.nodes:
            n.setmocktime(t)

    def slot(self):
        return self.now - REGTEST_GENESIS_TIME

    @staticmethod
    def error(node):
        return node.getposinfo()["producer"]["error"]

    @staticmethod
    def tip_slot(node):
        return node.getblock(node.getbestblockhash()).get("slot", -1)

    def next_slot(self, followers):
        n0 = self.nodes[0]
        slot = self.slot() + 1
        self.set_time(REGTEST_GENESIS_TIME + slot)
        self.wait_until(lambda: n0.getstakinginfo()["lastslot"] == slot or "too long" in self.error(n0), timeout=120)
        tip = n0.getbestblockhash()
        self.wait_until(lambda: all(f.getbestblockhash() == tip for f in followers), timeout=120)
        return slot

    def mine(self):
        deadline = time.time() + 10
        while time.time() < deadline and not self.main.getrawmempool():
            time.sleep(0.1)
        self.mine_main()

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
        key_file = os.path.join(self.options.tmpdir, "validators.key")
        with open(key_file, "w") as f:
            f.write("".join(key.hex() + "\n" for key in KEYS))

        self.now = max(int(time.time()), main.getblock(main.getbestblockhash())["time"]) + 5
        gap24 = (self.now - REGTEST_GENESIS_TIME) // EPOCH + EPOCHS_BEFORE
        self.log.info(f"The rule from epoch {gap24} on nodes 0 and 1; node 2 without it")
        self.restart_node(0, extra_args=self.side_args + self.rule_args(gap24) + [
            f"-validatorkeyfile={key_file}", "-validatoranchorbid=0.00001", "-validatoranchorbidstrategy=fixed", f"-mocktime={self.now}"])
        self.restart_node(1, extra_args=self.side_args + self.rule_args(gap24) + [f"-mocktime={self.now}"])
        self.restart_node(2, extra_args=self.side_args + [f"-mocktime={self.now}"])
        self.connect_all()
        self.set_time(self.now)

        self.log.info("Anchored, through the rule's epoch and the rise of the leads: a block of stake every slot, every epoch's seed and set")
        validators = sorted(v["pubkey"] for v in n0.getvalidators()["validators"])
        first_slot = None
        k = 0
        with n2.assert_debug_log(["bad-pos-sig"], timeout=60):
            while self.slot() < (gap24 + 5) * EPOCH:
                followers = [n1] if self.slot() + 1 >= (gap24 + 1) * EPOCH else [n1, n2]
                slot = self.next_slot(followers)
                first_slot = first_slot or slot
                if slot % EPOCH == 1:
                    epoch = slot // EPOCH
                    info = n0.getposinfo()
                    lead = OLD_LEAD if epoch < gap24 else min(NEW_LEAD, OLD_LEAD + EPOCH * (epoch - gap24))
                    assert_equal((info["seedlookaheadseconds"], info["setleadseconds"]), (lead, lead))
                    assert_equal(info["maxunanchoredslots"], OLD_LIMIT if epoch < gap24 else NEW_LIMIT)
                    assert_equal(n1.getposinfo()["seedlookaheadseconds"], lead)
                    assert_equal(n2.getposinfo()["seedlookaheadseconds"], OLD_LEAD)
                    vs = n0.getvalidators(epoch)
                    assert vs["known"], epoch
                    assert_equal(sorted(v["pubkey"] for v in vs["validators"]), validators)
                k += 1
                if k % 3 == 0:
                    self.mine()
        assert_equal(n0.getposinfo()["lastposslot"], self.slot())
        assert_equal(n1.getbestblockhash(), n0.getbestblockhash())
        # Every slot from the first has its block of stake (or a BMM block on the way: none here).
        produced = n0.getstakinginfo()["produced"]
        assert_greater_than_or_equal(produced, self.slot() - first_slot)

        self.log.info("Node 2 followed through the rule's epoch and split in the next one (another seed: another leader)")
        split = self.tip_slot(n2)
        self.log.info(f"  node 2 at slot {split}, epoch {split // EPOCH} slot {split % EPOCH}")
        assert_greater_than_or_equal(split, (gap24 + 1) * EPOCH - 1)
        assert_greater_than(gap24 * EPOCH + 2 * EPOCH, split)
        assert_equal(n2.getbestblockhash(), n0.getblockhash(n2.getblockcount()))

        self.log.info("With the leads at 160 s, a silence of the mainchain: blocks of stake go on to the rule's limit, never stopped by a seed")
        self.wait_until(lambda: len(main.getrawmempool()) > 0, timeout=60)
        for _ in range(NEW_LIMIT + 20):
            error = self.error(n0)
            assert "seed" not in error, error
            if "too long" in error:
                break
            self.next_slot([n1])
        assert "too long" in self.error(n0)
        info = n0.getposinfo()
        first = info["firstunanchoredslot"]
        assert_greater_than_or_equal(first, (gap24 + 3) * EPOCH)
        assert_equal(info["lastposslot"] - first, NEW_LIMIT - 1)
        assert_equal(n1.getbestblockhash(), n0.getbestblockhash())
        assert_peg_balance(main, [n0, n1])

        self.log.info("The mainchain comes back: the chain goes on")
        halted = n0.getblockcount()
        for _ in range(60):
            if n0.getblockcount() > halted + 5:
                break
            self.next_slot([n1])
            self.mine()
        assert_greater_than(n0.getblockcount(), halted + 5)
        self.wait_until(lambda: n1.getbestblockhash() == n0.getbestblockhash(), timeout=60)
        assert_peg_balance(main, [n0, n1])


if __name__ == '__main__':
    FastBlocksGap24RampTest(__file__).main()
