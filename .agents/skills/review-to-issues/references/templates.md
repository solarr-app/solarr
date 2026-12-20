# Review and issue templates

These are placeholders, not new Solarr findings.

Review issue template (title `Review: <journey or area>`, label `review`):

```markdown
# Review: <journey or area>

Date / revision or release: <what was reviewed>
Scope: <journeys, devices/viewports, input methods; untested areas>

## R01 — <observed problem>

- Context/reproduction: <steps and expected versus observed behavior>
- User impact: <blocked task, confusion, extra steps, frequency>
- Evidence: <screenshot/report link; reproduced or reported only>
- Suggested outcome: <what should become easier or clearer>
- Triage: <issue number(s), duplicate, or disposition with reason>
```

Issue template (status is a label: `ready`, `in progress`, `blocked`, `later`):

```markdown
### <user outcome>

- Source: <review issue and finding(s), e.g. #12 R03>
- Problem: <user job and observed friction>
- Blocked by / revisit when: <reason or trigger, if labelled blocked or later>
- Acceptance: <observable outcome, including relevant failure/empty states>
- Dependencies/decisions: <actual prerequisite, or none>
- Verification: <targeted regression and desktop/phone/keyboard journey>
```

A useful
acceptance example is: “For a failed download, show the recorded failure reason
and an available recovery action in the expanded row; both remain readable
and keyboard-accessible at phone and desktop widths.”
