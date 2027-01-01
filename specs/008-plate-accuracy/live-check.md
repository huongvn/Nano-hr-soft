# Live check: 008 Plate accuracy

Lab board .253 (RK3588S, worker on cores 4–7), 2026-12-31 to 2027-01-01, image built from this branch.

## 299 held-out photos, one photo each (SC-002)

| | Result | Needed |
|---|---|---|
| Accepted | 287 of 299 (96.0%) | ≥ 95% |
| Accepted and right | 285 of 287 (99.3%) | ≥ 99% |
| Time per photo, both models, p50 / p95 | 180 / 206 ms | |

Wrong: 59Y1xxxxx read as 59T1xxxxx, 59L2xxxx4 as 59L2xxxx1, by both models. 285 of 287 fits a true share from 97.5%.

## Rush hour, 30 minutes, 602 recognitions, two cameras

120 test vehicles, three made-up pictures of each (moved, turned, lighter or darker). A camera hung for 2 minutes and
1 in 100 answers took 3 seconds, on purpose.

| | Result | Needed |
|---|---|---|
| Accepted plates right | 587 of 588 (99.8%) | ≥ 99% |
| Accepted plates of the next vehicle (SC-005) | 0 | 0 |
| Needs checking (SC-003 is judged at the gate) | 38 of 626 (6.1%) | ≤ 5% at the gate |
| First photo p50 / p95 (SC-004) | 0.34 / 0.49 s | 0.5 s |
| Plate ready within 1.5 s, all / 40 a minute (SC-004) | 97.1% / 97.2% | 95% |
| Plate p50 / p95 | 0.78 / 1.43 s | |
| Acknowledged and applied (SC-007) | 602 of 602 | all |
| First and last time of day right (SC-007, all runs) | 121 of 121 people | all |

Suggestions from the register: 11, all right. Direction: 535 right, 11 right but to check, 34 to check, 21 unknown,
1 wrong. Worker 65% of one core on average, 585 MB; board at most 48 °C with 5 GB free.

The one accepted wrong plate is 59T1xxxxx again, in the other lane: its owner was not the recognised person, so
the register could not help.

The first, shorter run (114 recognitions) accepted 3 plates of the next vehicle and had 92.6% ready within 1.5 s. That led
to the two shortcuts in research R4.

## Not shown by this

- How right it is at the owner's gate, by day and night (SC-001, SC-003): T025.
- How much several real photos help: the pictures are variations of one photo, so the same glare stays in all.
- 120 vehicles were used again and again, so 587 of 588 is not 588 independent plates.
