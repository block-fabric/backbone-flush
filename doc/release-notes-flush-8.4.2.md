# Flush 8.4.2 (draft)

## Consensus: the 24-hour rule (eCash mainnet; every validator must upgrade)

Flush on eCash mainnet goes on for up to 24 hours without an eCash block, instead of 16 (owner request 2026-12-08, after
eCash went 12 hours without a block on 2026-12-06 and Flush halted 16 hours after the block the next anchor covered).

- **Activation**: epoch 1200, 2026-12-18 23:17:51 UTC (to be confirmed before the release). Every block before it is
  judged as by 8.4.1.
- **From it**: blocks of stake are valid up to 5760 slots (24 hours) after the first one no anchor covers (3840 before).
  The seed lookahead and the validator set lead rise from 32 hours by an hour an epoch to 48 hours at epoch 1216, so the
  leader seed still outlasts the limit when eCash's median time lags after a long silence, and no set is ever fixed after
  its seed is known. Epochs 1200 to 1216 share one validator set and one seed block; bonds, unbonds and jails then take
  effect about 49 hours after their anchor (33 before).
- **Hard fork: every validator and every node that follows Flush mainnet must run 8.4.2 before 2026-12-18 23:17:51 UTC.**
  A node of 8.4.1 or before leaves the chain at epoch 1201 (another seed) or at the 16-hour limit in a silence, whichever
  comes first. Validators that have not upgraded make blocks nobody else accepts, and miss their slots on the chain.
- Other networks: no change (`ecashbeta` and `ecashtest` have had these values from their first epoch).
- `getposinfo` reports `gap24epoch`; `maxunanchoredslots`, `seedlookaheadseconds`, `setleadseconds` and `gap` show the
  values in force.

Details: doc/ecash-sidechains.md, "The 24-hour rule".

## Not consensus

- A bid that waits long for its eCash block names the chain's newest block again (`-validatoranchorbidrefresh`, 30
  minutes), so the anchor that ends an eCash silence covers the blocks made during it.
