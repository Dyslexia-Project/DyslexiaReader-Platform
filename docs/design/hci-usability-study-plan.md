# Issue #62 — Sprint 3 Accessibility Audit and HCI Study Protocol

**Status:** Protocol ready for team review; audits, pilot and participant sessions are **NOT TESTED / NOT EXECUTED**. No outcomes are reported here.

**Prepared against:** Platform `0c505f5b62d06d9c4e909a729385191c38aed516`, 2026-12-05.

**Research owner:** Diana (#62), coordinating with Lucian and desktop/QA owners per the [roadmap](../management/project-governance-and-roadmap.md).

**Scope:** keyboard and Windows UI Automation (UIA), web accessibility, and formative comparison of Standalone, In-Situ Snippet, and Sidecar Dock. This is not a clinical trial or accessibility certification.

## 1. Readiness and evidence gate

[Issue #62](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/62) makes formal three-layout sessions dependent on [#61](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/61). At the 2026-12-05 analysis, #61 was closed and its reported commit `521a8f502532005f69b6aa0bb445c51e855b6f8d` was an ancestor of desktop main ([comparison](https://github.com/Dyslexia-Project/DyslexiaReader-Desktop/compare/521a8f5...main)). This establishes source availability at that time, not UIA compliance or the provenance of a future executable. Recheck the actual study artifact.

The moderator and QA reviewer complete this gate before recruiting for a fixed session date. A missing required capability means postpone dependent tasks; never mark it PASS because a mockup exists.

| Gate ID | Required evidence / decision | Initial status |
| --- | --- | --- |
| HG-01 | Pinned desktop commit/build includes #61; artifact provenance, OS support and installation recorded. | NOT TESTED |
| HG-02 | All three paradigms are available on that build, switch predictably, and support the same comparison tasks. | NOT TESTED |
| HG-03 | Preliminary keyboard/UIA smoke audit finds no unresolved critical/high barrier to the chosen tasks; consent and materials are accessible. | NOT TESTED |
| HG-04 | Stable import/review flows or explicitly disclosed fixed study fixtures; behavior is equivalent across layouts. No unimplemented feature is silently substituted. | NOT TESTED |
| HG-05 | Windows test device, screen reader and UIA inspector ready; browser/environment versions and display configuration recorded. | NOT TESTED |
| HG-06 | EN/RO materials reviewed, equivalence checked, original sources licensed/consented; failure fixtures deterministic and do not consume paid quota. | NOT TESTED |
| HG-07 | Approximately 6–8 participants recruited with suitable language/access needs; accessible information/consent process approved by the university supervisor as applicable. | NOT TESTED |
| HG-08 | Moderator/observer assigned; recording choice, access, storage location, retention date and withdrawal cutoff agreed before collecting data. | NOT TESTED |
| HG-09 | Non-study pilot completes the script; timing events, task caps, assistance script and counterbalancing schedule frozen and versioned. | NOT TESTED |

Native import/reconstruction tasks depend on #63/#64/#67 and relevant reader integration. A layout-only study can instead use preloaded fixed text, but that is a different declared scope: report it as such and leave upload/reconstruction usability untested. Do not mix live ML in one layout with perfect fixtures in another. No Windows/UIA execution is claimed from the macOS authoring environment.

## 2. Status, severity, and evidence conventions

Reuse the [existing demo checklist](accessibility-checklist-first-demo.md): **PASS** = implemented and verified; **FAIL** = implemented but behavior fails expectation; **NOT IMPLEMENTED** = confirmed absent from the tested build; **NOT APPLICABLE** = does not apply, with rationale; **NOT TESTED** = not yet evaluated. All blank test rows start NOT TESTED. Do not use NOT APPLICABLE to conceal missing functionality.

Severity is independent of test status:

| Severity | Operational definition |
| --- | --- |
| Critical | Essential workflow impossible without an accessible workaround, unrecoverable content loss, or serious study-data exposure. Stop the affected task. |
| High | Essential operation has a substantial accessibility barrier or repeatedly loses reading context; workaround is burdensome. Fix before the formal affected comparison. |
| Medium | Recoverable friction or misleading feedback; essential result remains achievable. |
| Low | Minor inconsistency with limited task impact. |

Each finding needs expected/actual behavior, repeatable steps, affected requirement, environment/build, and evidence reference. A screenshot cannot alone prove an accessible name, focus order, or announcement. Store UIA observations, actual screen-reader utterances, keyboard sequences and sanitized recordings where appropriate. Preserve original findings when retesting; append the new build and outcome.

## 3. Windows UIA and keyboard audit

Use the pinned Windows build with keyboard only, NVDA and/or Narrator (record versions), and an installed UIA inspection tool such as Accessibility Insights for Windows or Windows SDK Inspect. Record which tools were actually used. Test each paradigm, its Compact/Full toolbar when present, file dialog, snip flow, review dialog, and error state. Tool availability is a prerequisite, not a result.

Microsoft explains that standard controls have UIA providers while custom controls need equivalent provider implementation. Therefore inspect the custom-drawn reading surface and controls rather than inferring accessibility from visible text. [UI Automation providers overview](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-providersoverview)

| Audit ID | Procedure | Expected observation / evidence | Initial status |
| --- | --- | --- | --- |
| WA-01 | Inspect named controls and window/dialog titles in each layout. | Names identify action and visible label; control types and enabled/selected/toggle states are appropriate. Record relevant UIA properties. | NOT TESTED |
| WA-02 | Traverse forward/backward by keyboard; activate without a pointer. | Logical order, visible focus, no trap outside modal dialogs; Tab/Enter/Space/arrows retain native conventions. Record sequence. | NOT TESTED |
| WA-03 | Inspect/control buttons, toggles, selects, text fields and reader through UIA. | Appropriate patterns such as Invoke, Toggle, Selection, Value, RangeValue, Scroll and Text are exposed where relevant; do not demand every pattern on every control. Record supported/missing pattern and action result. | NOT TESTED |
| WA-04 | Read, navigate/select/copy text where the product supports it, including EN/RO diacritics. | Reading text is available through appropriate text accessibility exposure, not only painted pixels; source and suggested output are distinguishable without duplication. | NOT TESTED |
| WA-05 | Enter/exit each window paradigm, hide/restore reader, open/close dialogs, cancel capture. | Predictable foreground/focus restoration; no inaccessible hidden owner window; geometry does not obscure focused content. Record focused element before/after. | NOT TESTED |
| WA-06 | Trigger processing, completion, validation and service failures using controlled fixtures. | Status/failure is available without sight; appropriate focus/property/notification events reach assistive technology without repeated narration. Record actual utterances/events. | NOT TESTED |
| WA-07 | Operate custom drawing, resizing, snippet placement, docking and quick-access controls using available keyboard methods. | Essential actions have accessible controls/alternatives; unsupported keyboard region selection is recorded, not waived because Open File exists. | NOT TESTED |
| WA-08 | Test 100%, 150%, 200% display scaling, high contrast, and a second monitor if supported by study scope. | Controls remain reachable, text/focus not clipped; captured region and restored window stay in the usable work area. Record each configuration separately. | NOT TESTED |
| WA-09 | Open shortcut help; test documented mappings in and outside editable fields with screen reader on/off. | Visible mapping matches actual behavior; no override of essential OS/AT or text-entry commands. Existing proposed mappings are not silently changed. | NOT TESTED |
| WA-10 | Perform accept/revert, repeated mode switching and pending-speech cancellation. | Decision state persists, UIA state updates once, and old audio/highlights do not return. | NOT TESTED |

This is a scoped UIA compatibility audit, not a claim that WCAG certification applies to a native desktop application. Report audit coverage and untested controls explicitly.

## 4. Web accessibility audit

Run the implemented upload/reader flows in a recorded browser/screen-reader combination, preferably Windows Edge or Chrome with NVDA; include a second supported combination where resources permit. Inspect accessibility-tree semantics, keyboard behavior and actual output. Supplement with an installed automated checker; no scanner result substitutes for the manual checks below. Unavailable tooling is recorded rather than installed by this documentation task.

Map to [WCAG 2.2](https://www.w3.org/TR/WCAG22/): A and AA criteria below are a scoped matrix, not a complete conformance evaluation. Repeat across selection, preview, processing, failure, page navigation, and reconstruction review.

| Audit ID | Criterion / level | Test and expected behavior | Initial status |
| --- | --- | --- | --- |
| WB-01 | 2.1.1 Keyboard / A; 2.1.2 No Keyboard Trap / A | Complete browse/upload/review/recovery without a mouse. Escape exits temporary UI; normal content never traps focus. | NOT TESTED |
| WB-02 | 2.4.3 Focus Order / A; 2.4.7 Focus Visible / AA; 2.4.11 Focus Not Obscured (Minimum) / AA | Tab order is coherent; focus visible and not entirely hidden by author content. Project design additionally targets a fully unobscured focus indicator. | NOT TESTED |
| WB-03 | 1.3.1 Info and Relationships / A; 2.5.3 Label in Name / A; 4.1.2 Name, Role, Value / A | Controls expose labels, roles and state; accessible names contain visible labels. Inspect chooser, crop inputs, modes and dialog. | NOT TESTED |
| WB-04 | 3.3.1 Error Identification / A; 3.3.2 Labels or Instructions / A; 3.3.3 Error Suggestion / AA | Invalid file/page input identifies the problem and offers known recovery; details are associated with the relevant control. | NOT TESTED |
| WB-05 | 4.1.3 Status Messages / AA | Processing/outcome messages are programmatically exposed without stealing focus. No duplicate reading or per-word highlight narration. See [status guidance](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html). | NOT TESTED |
| WB-06 | 1.4.1 Use of Color / A; 1.4.3 Contrast (Minimum) / AA; 1.4.11 Non-text Contrast / AA | Check all three themes and overlays: ordinary text 4.5:1, large text 3:1; essential UI/states 3:1 as applicable. Text/shapes convey reconstruction beyond hue. | NOT TESTED |
| WB-07 | 1.4.4 Resize Text / AA; 1.4.10 Reflow / AA | At 200% text resizing, no lost content/function. At 320 CSS px viewport width (e.g. 1280 at 400% zoom), ordinary content requires no two-dimensional scrolling; document legitimate exceptions. [Reflow guidance](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html). | NOT TESTED |
| WB-08 | 1.4.12 Text Spacing / AA | Apply line 1.5, paragraph-after 2, letter 0.12, word 0.16 times font size together; no clipping or lost controls. [Spacing guidance](https://www.w3.org/WAI/WCAG22/Understanding/text-spacing.html). | NOT TESTED |
| WB-09 | 1.4.13 Content on Hover or Focus / AA | Tooltip can be dismissed, hovered and kept visible while needed; equivalent focus explanation; actions are in a dialog. [Hover/focus guidance](https://www.w3.org/WAI/WCAG22/Understanding/content-on-hover-or-focus.html). | NOT TESTED |
| WB-10 | 2.5.7 Dragging Movements / AA | Upload and crop can also be operated with a single pointer without dragging; separately check keyboard equivalence. [Dragging guidance](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html). | NOT TESTED |
| WB-11 | 2.5.8 Target Size (Minimum) / AA | Measure 24 × 24 CSS px targets or document a valid spacing/equivalent/inline/UA/essential exception. The existing 44 px design target is not the AA minimum. [Target-size guidance](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html). | NOT TESTED |
| WB-12 | 3.1.1 Language of Page / A; 3.1.2 Language of Parts / AA | Page and known EN/RO passages have appropriate language metadata; test pronunciation without requiring a specific voice to exist. | NOT TESTED |
| WB-13 | Project requirement, not a separate AA claim | Reduced-motion preference removes unnecessary motion; forced colors preserve markers; long suggestions have an efficient review route; no TTS autoplay. | NOT TESTED |

Use computed/rendered colors and real text size for contrast, not screenshots alone. Focus Appearance (2.4.13) is AAA and is not mislabeled as AA in this matrix. Report all untested applicable success criteria when describing scope; passing this table does not establish full WCAG conformance.

## 5. Research questions and participants

Questions: Which layout helps participants return between source material and reader with less effort? Where is reading comfort higher or lower? Can people find, understand and reverse an assisted word without losing their place? Which layout supports recovery from a controlled failure without lost content?

Recruit approximately 6–8 adult participants with self-reported reading/access needs relevant to the product, including people who identify as dyslexic where feasible. Do not require diagnostic documents, infer a diagnosis from performance, or portray a convenience sample of teammates as representative. Record familiarity with the application, preferred language and assistive technology only as necessary for interpretation. Screen-reader audit coverage is required independently of whether a screen-reader user is recruited.

This protocol assumes adults (18+). Including minors requires a separately approved consent/assent and safeguarding procedure; do not improvise it during a session. Explain in plain language: “We are testing the interface, not your reading or writing. You may pause, skip a task or stop. Recording is optional.” Offer the information sheet orally and in accessible text. Do not send personal handwriting or private documents to live services for the study.

Before collection, agree a named data custodian, restricted storage, deletion date, recording choice and withdrawal cutoff with the supervisor. Use IDs P01–P08, store consent/contact information separately, and share only anonymized findings. Do not place identifiable notes or recordings in the public repository. Participant-provided medical details are not needed. Record refusal to record as a valid choice, not a failed gate.

## 6. Environment, materials, and counterbalancing

Keep the same device, monitor arrangement, source application, window start positions and app build across layout conditions for a participant. Let the participant choose reading preferences and assistive technology during orientation; then hold them stable across conditions. Record changes requested for comfort; permit them and identify the comparability limitation. Use the same input modality across layouts for each participant rather than forcing unfamiliar equipment.

Prepare three equivalent material packs A/B/C in the participant's preferred language, each containing a three-page sample, a target passage, a clear source/reconstruction comparison, and a controlled recoverable service failure. Use neutral licensed/team-authored content and distinct passages to limit memorization. Match approximate length, complexity, annotation count and page task demands; bilingual participants need not read their less comfortable language. A language reviewer and pilot assess equivalence. Pack creation/validation remains a readiness task, not a completed result.

Use fixed extracted outputs to isolate layout effects, or the same live backend configuration across conditions with separately recorded latency. Clearly disclose mock stimuli and exclude ML-accuracy claims. Failure fixtures must be configured by the owning team in a test environment, without real billing or disabling production services.

Let S = Standalone, I = In-Situ Snippet, D = Sidecar Dock. Randomly assign the first six participants to the following schedule before testing; retain the assignment record. The example schedule also rotates material order independently so a pack is not always paired with the same layout.

| Schedule slot | Layout order | Material order | Initial session status |
| --- | --- | --- | --- |
| 1 | S → I → D | A → B → C | NOT TESTED |
| 2 | S → D → I | B → C → A | NOT TESTED |
| 3 | I → S → D | C → A → B | NOT TESTED |
| 4 | I → D → S | A → B → C | NOT TESTED |
| 5 | D → S → I | B → C → A | NOT TESTED |
| 6 | D → I → S | C → A → B | NOT TESTED |

For 7–8 participants, assign extra sequences before observing outcomes to reduce position imbalance and disclose the residual imbalance. Do not claim perfect counterbalancing with incomplete attendance. The six-slot schedule balances each layout's ordinal position, not every possible layout/material pairing.

## 7. Session script and timed tasks

Plan approximately 45–60 minutes including orientation and breaks; shorten on request. Moderator introduces the purpose and consent, then demonstrates controls on a separate practice passage. Give each layout a short untimed orientation. During timed tasks, use quiet performance followed by retrospective questions; do not demand concurrent think-aloud in only one condition.

Read the goal without naming the exact control. Confirm the participant is ready; say “Begin” and record the start event. Allow a neutral reminder of the goal if asked and log it. After 60 seconds of interaction time without progress, ask “Would you like a hint?” If accepted, give the prepared task-specific hint and mark assisted completion. Proposed cap: 180 seconds of interaction time per task, excluding recorded system waits and agreed breaks; pilot may revise this before the formal protocol is frozen. Stop earlier for discomfort or inability to proceed. These are moderator limits, not product performance targets.

Repeat the same four tasks in each layout with its assigned material pack:

| Task ID / goal script | Exact start event | Exact successful end event | Prepared hint / observations |
| --- | --- | --- | --- |
| HT-01 “Open this sample and make its first page available for reading.” | Moderator says Begin with the source app and reader in the recorded starting state. | Participant explicitly hands off the result and page 1 text is displayed in the reader, without losing the configured profile. | “Look for a way to open a file.” Count wrong entry points, focus loss and canceled actions. If only preloaded text is available, omit this task and report the scope reduction. |
| HT-02 “Find the marked passage on page 2, check it against the source, then return to the same place in the reader.” | Begin with reader page 1 and source page 1 visible/available. | Participant identifies the correct passage, checks the source, and returns with the page-2 passage visible in the reader. | “There are controls for moving between pages.” Record page/window switches and lost-location events; a wrong passage is not success. |
| HT-03 “Inspect the suggested word, keep the machine transcription, switch to Literal and back to Assisted, and check your choice is still there.” | Begin with the fixed target annotation on page 2 and no review dialog open. | Assisted mode displays the target's literal form and the participant identifies that their decision persisted. | “Look for a way to review suggested words.” Record accidental acceptance, explanation comprehension and focus restoration. |
| HT-04 “Try this next sample. If it cannot be read, recover and continue with your earlier passage.” | Begin with the earlier reader intact and the configured recoverable-failure input available. | After the controlled failure, participant returns to the earlier passage with text/page/decisions preserved and can identify the next available retry action. | “Your earlier reading may still be available.” Record recovery start/end, attempts, help and data loss. No real quota is consumed. |

For HT-04, recovery timing specifically starts when the failure message becomes perceivable (visible and, for screen-reader participants, announced). It ends at the successful recovered state above. Record delayed/missing announcements as a finding and preserve both timestamps if they differ. If recovery is impossible, stop and record failure, not a fabricated duration-to-success.

After each layout, ask: “How comfortable was reading in this layout?” Use **1 very uncomfortable, 2 uncomfortable, 3 somewhat uncomfortable, 4 neither, 5 somewhat comfortable, 6 comfortable, 7 very comfortable**. Then ask what helped, what interrupted reading, and whether they could understand and undo the suggestion. At the end ask preference and reasons; do not imply that one layout is expected to win. Offer breaks between conditions.

### Timing and outcome definitions

Record elapsed time from the defined start to success/stop. Log every external wait interval from confirmed request submission until the corresponding usable result/error is available. If requests overlap, subtract the union of wait intervals once. Record agreed breaks separately. **Non-waiting elapsed = total elapsed − external-wait union − breaks**; it is an operational interaction-time proxy, not a pure measure of human cognition. Do not subtract decision time or time spent reading messages. Report raw elapsed and wait time alongside it.

Task outcomes are independent success, assisted success, failed, abandoned, or not attempted; these describe participant behavior, not the technical audit status. For a test with no execution keep status NOT TESTED and outcome blank. Record the precise stop event, wrong-result attempts and help supplied. Avoid averaging failed/capped tasks as if completed successfully.

## 8. Ready-to-use blank evidence templates

Duplicate these templates into the team's approved private study store for execution. Place only anonymized aggregate findings in project documentation after review. Empty fields below intentionally contain no observations.

### Environment and readiness record

| Field | Value |
| --- | --- |
| Record / protocol version / date / tester | |
| Desktop SHA / artifact hash / #61 inclusion evidence | |
| Platform SHA / API + ML versions / mock or live mode | |
| OS edition/build / browser version / screen reader version | |
| UIA inspector / automated checker and version | |
| Monitor resolution / scaling / arrangement / source application | |
| Network / failure fixture / voice / language / theme / profile | |
| Gate evidence references / deviations / reviewer | |
| Gate execution status | NOT TESTED |

### Accessibility finding and severity

| Finding ID | Audit/requirement ID | Build / layout / state | Steps and input | Expected | Actual / utterance | Evidence | Severity / rationale | Owner | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | NOT TESTED |

### Participant/session notes

| Field | Value |
| --- | --- |
| Participant ID / schedule slot / language | |
| Consent recorded / recording permission / withdrawal terms explained | |
| Experience / preferred input and assistive technology (optional) | |
| Layout/material order / selected preferences | |
| Moderator / observer / date / environment record | |
| Breaks / assistance / deviations / participant comments | |
| Session execution status | NOT TESTED |

### Task completion data

| Participant | Layout / pack | Task | Start | End/stop | Elapsed s | Wait intervals / union s | Break s | Non-waiting elapsed s | Outcome / help | Evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | | | NOT TESTED |

### Comfort ratings and observations

| Participant | Layout / pack | Comfort 1–7 | Reason in participant's words | Context loss / fatigue / breaks | Anonymized quote permission | Status |
| --- | --- | --- | --- | --- | --- | --- |
| | | | | | | NOT TESTED |

### Error recovery

| Participant / layout | Fixture / failure category | Visible time | Announced time | Recovery start/end | Recovery s / external wait s | Actions / retries / help | Text/page/decisions preserved? | Outcome / evidence | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | | | NOT TESTED |

### Retesting record

| Original finding | Original build/status | New build | Retest date / tester / environment | Same steps/input? | Actual / evidence | Remaining limitation | Retest status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| | | | | | | | NOT TESTED |

## 9. Analysis and reporting

Check missing data and protocol deviations before comparison. Report counts and denominators for independent/assisted completion, failed/abandoned tasks and recovery. Show paired participant times by layout and medians/ranges for successful comparable tasks; separate system latency. Summarize comfort as an ordinal distribution with individual ratings and participant explanations. Do not report only an average that hides opposing preferences.

Code observations into discoverability, focus/navigation, source switching, explanation/trust, context preservation and recovery; retain contradictory observations. Link actionable findings to requirement IDs and owners. Treat reading comfort and speed as separate outcomes: faster interaction does not establish better reading or comprehension. A brief passage-understanding check may help interpretation if piloted equally, but is not a clinical or standardized reading assessment.

Limitations to report: small convenience sample, language/experience variation, order and practice effects, imperfect pack equivalence, fixed versus live stimuli, device/AT configuration, network latency, and untested features. Do not infer clinical effectiveness, diagnostic properties, statistical population superiority, or ML accuracy from this formative study. No findings or numeric improvements exist until sessions are executed.

Final report structure: scope/builds and readiness evidence; participant summary without identities; method/order/materials; audit coverage by status; per-task outcomes/timings; comfort/recovery observations; prioritized findings with evidence and owners; retest status; limitations and next actions. Keep original results and subsequent retests distinguishable.

## 10. Protocol acceptance and traceability

| Requirement ID | Completion condition | Current execution status |
| --- | --- | --- |
| H62-01 | Readiness gate completed against the actual artifact, including #61 and all three layouts. | NOT TESTED |
| H62-02 | Windows audit records properties/patterns, keyboard behavior and text exposure across declared views. | NOT TESTED |
| H62-03 | Web audit records manual and automated coverage with applicable WCAG IDs and untested scope. | NOT TESTED |
| H62-04 | Pilot fixes the script; approximately 6–8 consented sessions use recorded counterbalancing and timing events. | NOT TESTED |
| H62-05 | Report separates task outcomes, latency, comfort and recovery; preserves limitations and evidence. | NOT TESTED |
| H62-06 | Findings receive severity/owner and retests retain the original result. | NOT TESTED |

Link findings to U62 requirements in [upload UX](upload-studio-ux.md), R62 requirements in [reconstruction feedback](reconstruction-feedback.md), and T62 requirements in the [taxonomy](dyslexic-handwriting-taxonomy.md) where applicable. These new IDs do not renumber the historical first-demo checklist. This package completes protocol preparation only; Sprint 3 execution remains deferred until the gate is satisfied.
