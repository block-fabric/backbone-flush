# Flush 8.4.2 (draft)

## Consensus: the 24-hour rule (eCash mainnet; every validator must upgrade)

Flush on eCash mainnet goes on for up to 24 hours without an eCash block, instead of 16 (owner request 2026-12-08, after
eCash went 12 hours without a block on 2026-12-06 and Flush halted 16 hours after the block the next anchor covered).

- **Activation**: epoch 1536, 2027-01-01 23:17:51 UTC. Every block before it is judged as by 8.4.1.
- **From it**: blocks of stake are valid up to 5760 slots (24 hours) after the first one no anchor covers (3840 before).
  Nothing else changes: the leader seed and the validator sets are as before (32-hour lookahead and set lead; bonds still
  count about 33 hours after their anchor).
- **Known limitation**: the 24 hours hold only while the median time of the last eCash block lags it by at most 9 hours;
  past that the leader seed runs out first and blocks of stake stop at 33 hours less the lag. A healthy eCash lags about
  50 minutes, but a block landing after a long silence can lag by more than the silence (about 13 hours after a 12-hour
  silence): a second silence right after one would then stop the chain at about 20 hours.
- **Hard fork: every validator and every node that follows Flush mainnet must run 8.4.2 before 2027-01-01 23:17:51 UTC.**
  A node of 8.4.1 or before leaves the chain the first time a mainchain silence passes 16 hours of blocks without an
  anchor after that time. A validator that has not upgraded then makes blocks nobody else accepts.
- Other networks: no change (`ecashbeta` and `ecashtest` have had the 24-hour limit from their first epoch).
- `getposinfo` reports `gap24epoch`; `maxunanchoredslots` and `gap.unanchoreduntil` show the limit in force.
- The anchor bidder's stall boost (`-validatoranchorbidescalation`, half the limit) starts 12 hours into a run from then.

Details: doc/ecash-sidechains.md, "The 24-hour rule".

## Not consensus

- A bid that waits long for its eCash block names the chain's newest block again (`-validatoranchorbidrefresh`, 30
  minutes), so the anchor that ends an eCash silence covers the blocks made during it.
