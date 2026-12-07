# Specification Quality Checklist: Canopi Gateway — FaceID and Lift Through One Connection

**Purpose**: Validate specification completeness and quality before proceeding to planning

**Created**: 2026-12-07

**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- **The spec stays at the behaviour level.** It names domain concepts from the contract
  in plain words: lift key, "always allowed" time, unlimited passes. The exact message
  names (`setUserPower`, `TimeLog_v2`…) belong to the contract and the plan.
- **Owner decisions.** All four are recorded under Clarifications (2026-12-07). No
  clarification marker was needed.
- **Defaults to confirm in `/speckit-clarify` if wanted:**
  - gateway alerts stay until acknowledged (FR-016);
  - managing gateways uses the 004 access-control permission (FR-020);
  - the floor screens warn about levels that give someone several non-lobby floors on
    a direct-mode lift.
