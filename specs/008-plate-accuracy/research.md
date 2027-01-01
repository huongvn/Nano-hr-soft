# Research: 008 Plate accuracy

Measured on the lab board .253 (RK3588S, cores 4–7, 4 threads) on 2026-12-31 with the 299
held-out photos. No photo is in the repository.

## R1. When is one photo enough confidence?

**Decision**: a photo is *sure* when both models give the same plate and the surer of the two reaches
the minimum confidence (70% as today). A model's confidence stays that of its weakest character.

| Rule for photos where both agree | Accepted | Wrong |
|---|---|---|
| No limit | 287 (96.0%) | 2 |
| **The surer reading ≥ 70%** | **287 (96.0%)** | **2 (99.3% right)** |
| The main model ≥ 70% | 284 (95.0%) | 2 |
| Both ≥ 80% | 279 (93.3%) | 2 |

**Rationale**: a stricter limit only removes right plates. Both wrong ones have 97–99% confidence in both
models, so no limit finds them. The differences are 3 to 8 photos, too few to tune anything on.

**Alternatives**: a stricter limit (above); larger plate finders (113–115 of 120 against 114); picking the
more confident of two models (287–290 right, but nothing says which are wrong).

## R2. The second model

**Decision**: `cct-xs-v2-global-model` on the crop the main model gets. `HORILLA_PLATE_OCR_SECOND_MODEL`
sets another default. Two names of the same model (`x` and `x.onnx`) count as identical.

**Rationale**: 289 of 299 right alone, 6–12 ms, already licensed and packaged like the first. Both
come from the same project, so their mistakes are not fully independent: 2 of 299 are shared.

If one reader cannot run, the other one reads alone and nothing is accepted (FR-004).

## R3. Taking the extra photos

**Decision**: the first photo is taken as today by the 8 pull threads. The next ones are taken 0.3 s
apart by 4 other threads from a list in memory. They give way when a first photo of the same camera is
waiting or being taken, and never start later than the 3 s limit. A photo identical to the previous one
is not kept.

**Rationale**: first photos keep their threads (FR-006). If the worker stops, only extra photos are lost;
upkeep then lets the capture finish with the photos it has.

**Alternatives**: more photos inside the pull thread (a busy moment would use up all 8 threads);
one queue row per photo (more database work for something that need not survive a restart).

## R4. How many photos are read

**Decision**: read in order and stop as soon as two photos are sure of the same plate. The remaining photos
are read only if the first two do not settle it. Two shortcuts:

- One sure photo is enough when it shows a plate registered to the recognised person: the register is a third
  source that agrees.
- If the plate finder sees no plate at all in the first photo, the lane is empty: no other photo is read.

**Rationale**: reading takes about 0.18 s and the board reads one at a time. At 40 recognitions a minute
with two cameras, reading all 3 photos would keep it busy 72% of the time and queue up in busy moments;
reading 2 needs about 48%. The second photo is what can catch a mistake both models share.

Without the shortcuts the first simulation on the board (114 recognitions, 2026-12-31) accepted 3 plates of the next
vehicle, all in a lane that was empty in the first photo, and only 92.6% of plates were ready within 1.5 s.

**Alternatives**: accept after the first sure photo (fastest, but no better than 99.3%, which the spec
notes may truly be 97.5%).

## R5. Combining photos

**Decision**, once the photos are read:

1. No plate in the first photo, two photos sure of different plates, or a photo whose plate is 3 or more characters away from the
   earliest one: possibly two vehicles. The earliest photo's plate is the candidate, needs checking.
2. Otherwise the plate with the most readings wins (then confidence). It is accepted when at least one photo
   is sure of it and it has more than half of all readings.
3. Otherwise needs checking.

With one photo this is exactly R1. **Not measured**: the collection has one photo per vehicle, so how much
several photos help is only known at the gate.

## R6. The registered plate

**Decision**: "one character away" is one character changed, missing or added. A suggestion needs exactly one
such enabled plate of the recognised person in the same company, and the reading itself must not be
a registered plate. An otherwise accepted plate with a suggestion becomes "Needs checking".

**Rationale**: this is the only way to catch a mistake both models make in every photo (59Y1 608.11 read as
59T1 608.11). It never accepts anything, so a borrowed vehicle is not hidden. The price is a check when
someone really comes with an unregistered plate one character away, which is rare.

## R7. Keeping what the system decided

**Decision**: `auto_accepted` and `plate_raw` keep the automatic decision when a person changes the plate.
Results of the random sample are stored apart from ordinary corrections.

**Rationale**: people correct plates that look wrong, so ordinary corrections are not a fair sample. The page
shows the sample's share with the lowest true share it is consistent with (Wilson, 95%).
