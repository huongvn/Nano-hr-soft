# Specification Quality Checklist: Access Control on EBKN FaceID Terminals

**Purpose**: Validate specification completeness and quality before proceeding to planning

**Created**: 2026-12-03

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

- **Terminal limits.** The spec states the EBKN limits: 50 time patterns per terminal,
  and 5 windows per person per day. They are capacity constraints the officer meets in
  the UI (FR-013), not implementation choices. Protocol field names stay in the Input
  quote only.
- **Owner decisions.** All nine are recorded under Clarifications (Session
  2026-12-03), so no clarification marker was needed.
- **Added default: FR-011a**, a switch-on review before validity dates take effect. It
  keeps "nothing changes until you assign rules" true for the dates as well. Without
  it, deploying would lock out every enrolled employee whose Contract End Date has
  already passed. The owner can drop it in `/speckit-clarify`.
- **Defaults to confirm in `/speckit-clarify` if the owner wants:**
  - holidays are ignored (the weekday windows apply);
  - night windows are entered as two windows;
  - refused scans are stored but not shown on a screen.
