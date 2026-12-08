// Copyright (c) 2026 The Chains developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef BITCOIN_POS_PARAMS_H
#define BITCOIN_POS_PARAMS_H

#include <serialize.h>
#include <uint256.h>

#include <algorithm>
#include <cstdint>
#include <limits>
#include <vector>

namespace Consensus {

/** A validator of the fixed set a network starts with: its BIP340 x-only key, and its stake (weight). */
struct PosValidator {
    uint256 pubkey;
    int64_t stake{1};
    SERIALIZE_METHODS(PosValidator, obj) { READWRITE(obj.pubkey, obj.stake); }
    friend bool operator==(const PosValidator&, const PosValidator&) = default;
};

/**
 * The least validators a set needs to make blocks of stake in an epoch (PosParams::MinActiveValidators): `before` up to
 * the fewer-validators fork (PosParams::min_validators_fork_epoch), `after` from it.
 */
struct MinValidatorsRule {
    uint32_t before{4};
    uint32_t after{3};
    int64_t fork_epoch{std::numeric_limits<int64_t>::max()};
    uint32_t At(int64_t epoch) const { return epoch >= fork_epoch ? after : before; }
    friend bool operator==(const MinValidatorsRule&, const MinValidatorsRule&) = default;
};

/**
 * The parameters of FastBlocks' blocks of stake (PoS blocks), next to the merged mined blocks of the
 * sidechain template (BMM blocks). See doc/fastblocks.md. Integers only.
 */
struct PosParams {
    //! Time of slot 0 (the chain's first block); slot s starts at genesis_time + s * slot_seconds.
    int64_t genesis_time{0};
    //! One PoS block per slot at most.
    int64_t slot_seconds{30};
    //! Slots per epoch (the leader seed changes every epoch).
    int64_t slots_per_epoch{120};
    //! PoS blocks are valid only with at least this many validators (before min_validators_fork_epoch: MinActiveValidators).
    uint32_t min_active_validators{4};
    /**
     * Hard fork (the fewer-validators fork): from this epoch a validator set counts as active with
     * min_active_validators_after validators, rather than min_active_validators. Every set, those of the bootstrap
     * included, is judged by the epoch it is used for (ValidatorSet::Active(epoch)). A node without the fork refuses the
     * blocks of stake of a smaller set from it on. Never (the largest int64) unless a network sets it; regtest unless
     * -testactivationheight=minvalidators@<epoch> (an epoch, not a height).
     */
    int64_t min_validators_fork_epoch{std::numeric_limits<int64_t>::max()};
    uint32_t min_active_validators_after{3};
    /** The rule of the least validators, as these parameters set it (what a ValidatorSet keeps). */
    MinValidatorsRule MinValidators() const { return {.before = min_active_validators, .after = min_active_validators_after, .fork_epoch = min_validators_fork_epoch}; }
    /** The least validators a set used for `epoch` needs to make blocks of stake: the one rule every check takes. */
    uint32_t MinActiveValidators(int64_t epoch) const { return MinValidators().At(epoch); }
    //! At most this many validators take part; the rest are ignored (highest stake first, then lower key).
    uint32_t max_validators{100};
    /**
     * A PoS block is valid only within this many slots of the first PoS block that no anchor covers
     * yet: without anchors from the mainchain, PoS blocks stop after so long.
     */
    int64_t max_unanchored_slots{120};
    /**
     * A BMM block may carry transactions only when the mainchain block before the one that
     * committed to it is at least this much later (median time) than the last PoS block.
     */
    int64_t stall_seconds{1800};
    //! The producer of a PoS block may keep at most this share of its fees, in basis points; the rest goes to the pot.
    //! Below fee_split_height only.
    int64_t producer_share_bps{5000};
    /**
     * The first block (of this chain) of the fee split (pos/feesplit.h): the fees of peg transactions go
     * to the BMM bidder, the other fees split between the bidder and the validator pool by the spacing of
     * mainchain blocks, the pool shared by stake among the validators of each epoch; the producer of a
     * block of stake keeps none. Below it, producer_share_bps. Main, the test network and signet 0;
     * regtest never,
     * unless -testactivationheight=feesplit@<height>.
     */
    int fee_split_height{0};
    /**
     * The first block (of this chain) whose bidder's share of ordinary fees takes the second curve
     * (pos/feesplit.h, FeeCurve::LINEAR: 50 % at S <= 60 s, 5 points less a minute, 20 % from 420 s);
     * below it, the first (FeeCurve::FIRST). Main, the test network and signet 0; regtest never,
     * unless -testactivationheight=feecurve2@<height>.
     */
    int fee_curve2_height{0};
    /**
     * The first block (of this chain) of the liveness fix (found on eCash betanet slot 99, where it jailed every
     * genesis validator): the first block of stake charges no slot before it (the chain had no block of stake yet,
     * so nobody's to fill), and a peg step applies no liveness jails if they would leave the set it makes with fewer
     * than min_active_validators (blocks of stake would stop for want of validators). Below it, the rules before.
     * Never on the networks that have launched without it; regtest 0, unless -testactivationheight=jailfix@<height>.
     */
    int jail_fix_height{std::numeric_limits<int>::max()};
    /**
     * The spacing of mainchain blocks the fee curves are drawn for (pos/feesplit.h): S is taken as
     * S * FEE_SPLIT_TARGET_SPACING / fee_target_spacing, so that the split is 50/50 at this spacing and below
     * and falls as there for slower blocks (the second curve: 5 points per fee_target_spacing above it, to 20 %
     * at seven times it). 60 seconds on the Chains networks (the curves as they were); 600 on the eCash
     * networks, whose blocks are ten minutes apart (at 60 every eCash block would put the bidder at the floor).
     */
    int64_t fee_target_spacing{60};
    //! A PoS block may be this far ahead of the node's clock, at most.
    int64_t max_future_seconds{2};
    //! Not consensus: wallets call a block final once this many anchors cover it.
    int final_anchors{6};
    /**
     * Not consensus: the headers whose signature the node cannot check yet (their epoch's set made by
     * an anchor it has not connected) that an outbound (or manual) peer may hold until their blocks
     * are connected, and the bytes of their blocks the node stores (apart from the block files) for
     * it; an inbound peer's, smaller, and how many inbound peers may hold any at once. Each peer has
     * its whole budget, whatever the others hold. Worst case, node-wide (19 outbound and manual peers
     * at most, and 8 inbound ones): 194,000 headers (about 120 MB of memory) and 672 MiB of blocks.
     * See doc/fastblocks.md, "Headers and blocks the node cannot check yet".
     */
    int64_t unchecked_headers_per_peer{10000};
    int64_t unchecked_block_bytes_per_peer{int64_t{32} << 20};
    int64_t unchecked_headers_per_inbound_peer{500};
    //! (More than a block of the largest size.)
    int64_t unchecked_block_bytes_per_inbound_peer{int64_t{8} << 20};
    int64_t unchecked_inbound_holders{8};
    /**
     * The validators the chain starts with, a bootstrap (regtest's -posvalidators): in the set until
     * jailed or banned, with their stake as weight on top of what they bond. None on the main and test
     * networks, which start merged mined only, until enough stake is bonded (doc/fastblocks.md, "Staking").
     */
    std::vector<PosValidator> genesis_validators;

    //
    // Staking (doc/fastblocks.md, "Staking"). Amounts in satoshis.
    //

    //! A validator takes part only with at least this much bonded (a genesis validator whatever it bonds).
    int64_t min_stake{100'000'000};
    //! Unbonded coins are paid this many anchors after the unbond (about two days on the main network).
    int64_t unbonding_anchors{2880};
    /**
     * A proof that a validator signed twice is valid in a block whose chain has at most this many
     * anchors more than the one that fixed the validator set of the offence's epoch.
     */
    int64_t evidence_window_anchors{1440};
    /**
     * The leader seed of an epoch is the hash of the highest mainchain block whose median time is at
     * least this long before the epoch starts.
     */
    int64_t seed_lookahead_seconds{1200};
    /**
     * The validator set of an epoch is the one the newest anchor made whose slot is before the epoch before it, and
     * at least this long before the epoch starts (pos::SetBoundary). 0: an epoch before only, which keeps the set
     * fixed before the seed's block can exist as long as seed_lookahead_seconds is at most an epoch (the Chains
     * networks). Where the seed is taken longer before (the eCash networks: blocks of stake go on through hours
     * without a mainchain block, doc/ecash-sidechains.md), this is seed_lookahead_seconds: no bond made once the
     * seed's block is known counts in its epoch's set, so a validator cannot pick a key or a stake for a seed.
     */
    int64_t set_lead_seconds{0};
    /**
     * The long-gap rule (doc/ecash-sidechains.md, "A mainchain gap"): from epoch gap_epoch, the seed lookahead, the set
     * lead and the unanchored limit are these instead, sized so that blocks of stake go on for 24 hours without BMM and
     * no seed stops them first (the mainchain's median time lags its last block by hours when its blocks are sparse:
     * betanet, 2026-10-24, 5 h 20 min, which stopped blocks of stake four hours into a gap at the earlier values). Never (the maximum) on the networks without it. Per epoch for the seed and the set (an epoch has one
     * of each), per slot's epoch for the unanchored limit.
     */
    int64_t gap_epoch{std::numeric_limits<int64_t>::max()};
    //! Not consensus: the least feerate a validator's anchorer bids, per 1000 vbytes (2 sat/vB on the eCash networks).
    int64_t min_bid_rate_per_kvb{0};
    int64_t gap_seed_lookahead_seconds{0};
    int64_t gap_set_lead_seconds{0};
    int64_t gap_max_unanchored_slots{0};
    /**
     * The bootstrap (doc/ecash-sidechains.md, "The bootstrap"): before epoch bootstrap_end_epoch the validator set of an
     * epoch is the newest anchor's before the epoch before it (set lead 0, as on the Chains networks), so that bonds count
     * within one to two hours of their anchor; from it on the set lead is SetLead's, and no lower than the bootstrap's last
     * (pos::SetBoundary: the epochs from bootstrap_end_epoch - 1 share one set until the long lead passes it). 0: none.
     */
    int64_t bootstrap_end_epoch{0};
    /**
     * Blocks of stake from this height only (FastBlocksHooks::LeaderOf: none below it). eCash mainnet: 10, the first
     * block of Flush 8.3.5's rules (the 16-hour limit, the 32-hour lead and the bootstrap); the blocks below it, all
     * merged mined, are judged as by 8.3.4 (no rule they depend on changed). 0: from the first block.
     */
    int fork_height{0};
    /**
     * The 24-hour rule (doc/ecash-sidechains.md, "A mainchain gap", "The 24-hour rule"; owner request 2026-12-08, after
     * eCash went 12 hours without a block on 2026-12-06): hard fork, from epoch gap24_epoch the unanchored limit is
     * gap24_max_unanchored_slots, and the seed lookahead and the set lead rise to gap24_seed_lookahead_seconds and
     * gap24_set_lead_seconds by an epoch's length an epoch (Ramp: the time the seed is taken at and the set boundary stay
     * where they were at gap24_epoch until the longer lead passes them, so neither goes back and none skips an anchor).
     * Before it every value is the long-gap rule's (or the one before it), as 8.4.1 has them. Never (the maximum) on the
     * networks without it; regtest unless -testposparam=gap24_epoch@<epoch>.
     */
    int64_t gap24_epoch{std::numeric_limits<int64_t>::max()};
    int64_t gap24_max_unanchored_slots{0};
    int64_t gap24_seed_lookahead_seconds{0};
    int64_t gap24_set_lead_seconds{0};
    bool GapActive(int64_t epoch) const { return epoch >= gap_epoch; }
    bool Gap24Active(int64_t epoch) const { return epoch >= gap24_epoch; }
    bool Bootstrap(int64_t epoch) const { return epoch < bootstrap_end_epoch; }
    /** The seed lookahead and the set lead of the rules before the 24-hour rule. */
    int64_t SeedLookaheadBefore24(int64_t epoch) const { return GapActive(epoch) ? gap_seed_lookahead_seconds : seed_lookahead_seconds; }
    int64_t SetLeadBefore24(int64_t epoch) const { return Bootstrap(epoch) ? 0 : GapActive(epoch) ? gap_set_lead_seconds : set_lead_seconds; }
    /**
     * From `from` (the value of the epoch before gap24_epoch) to `to`, `k` epochs into the 24-hour rule: up by an epoch's
     * length an epoch, so that the epoch's start less the value (the seed's time, the set boundary's) stays where it was
     * at gap24_epoch until `to` is reached, then moves on an epoch an epoch. Down at once (a later time, never an earlier).
     */
    int64_t Ramp(int64_t from, int64_t to, int64_t k) const
    {
        const int64_t epoch_seconds{slots_per_epoch * slot_seconds};
        if (to <= from || epoch_seconds <= 0) return to;
        if (k >= (to - from + epoch_seconds - 1) / epoch_seconds) return to;
        return from + std::max<int64_t>(k, 0) * epoch_seconds;
    }
    int64_t SeedLookahead(int64_t epoch) const
    {
        if (!Gap24Active(epoch)) return SeedLookaheadBefore24(epoch);
        return Ramp(SeedLookaheadBefore24(gap24_epoch - 1), gap24_seed_lookahead_seconds, epoch - gap24_epoch);
    }
    int64_t SetLead(int64_t epoch) const
    {
        if (!Gap24Active(epoch) || Bootstrap(epoch)) return SetLeadBefore24(epoch);
        return Ramp(SetLeadBefore24(gap24_epoch - 1), gap24_set_lead_seconds, epoch - gap24_epoch);
    }
    /** The unanchored limit for a block of stake at `slot` (the networks set it never lower for a later slot). */
    int64_t MaxUnanchoredSlots(int64_t slot) const
    {
        if (slots_per_epoch <= 0) return max_unanchored_slots;
        const int64_t epoch{slot / slots_per_epoch};
        return Gap24Active(epoch) ? gap24_max_unanchored_slots : GapActive(epoch) ? gap_max_unanchored_slots : max_unanchored_slots;
    }
    /** The largest unanchored limit of any slot: what walks of the block index that bound a run of blocks of stake allow for. */
    int64_t MaxUnanchoredSlotsEver() const
    {
        int64_t most{max_unanchored_slots};
        if (gap_epoch != std::numeric_limits<int64_t>::max()) most = std::max(most, gap_max_unanchored_slots);
        if (gap24_epoch != std::numeric_limits<int64_t>::max()) most = std::max(most, gap24_max_unanchored_slots);
        return most;
    }
    //! Signing two blocks for one slot costs this share of the stake (bonded and unbonding), in basis points.
    int64_t slash_bps{1000};
    //! The block that carries the proof is paid 1/reporter_share_divisor of the penalty; the rest goes to the pot's reserve.
    int64_t reporter_share_divisor{8};
    //! A validator that made less than this share of the blocks it led in an epoch (basis points) ...
    int64_t liveness_min_bps{5000};
    //! ... having led at least this many slots ...
    int64_t liveness_min_assigned{10};
    //! ... is left out of the validator sets for this many epochs more (jailed; no coins are lost).
    int64_t jail_epochs{1};
    //! Each anchor pays 1/pot_reserve_anchors of the pot's reserve (penalties) with the pot.
    int64_t pot_reserve_anchors{1440};
    /**
     * SidechainParams::main_activation_height, the mainchain block that activated this chain in its slot:
     * the leader seed comes from mainchain blocks from it on only (below it, the seed has no mainchain
     * hash). A new record of the mainchain starts there (Mainchain::Base), one kept from an earlier
     * release at 0: the seed must not depend on which.
     */
    int main_activation_height{0};
};

} // namespace Consensus

#endif // BITCOIN_POS_PARAMS_H
