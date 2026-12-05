# Issue #62 — Upload Studio and Native Import UX

**Status:** Sprint 2 design specification; proposed runtime behavior, not an implementation or audit result.

**Baseline:** Platform `0c505f5b62d06d9c4e909a729385191c38aed516`, inspected 2026-12-05.

**Scope:** [#62](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/62); consumers: [#63 desktop](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/63), [#66 web](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/66), [#67 API](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/67), [#64 ML](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/64), [#68 usage](https://github.com/Dyslexia-Project/DyslexiaReader-Platform/issues/68).

## 1. Evidence, boundaries, and related specifications

| Classification | Baseline evidence and consequence |
| --- | --- |
| Verified source behavior | The [web playground](../../frontend/src/App.tsx) supports reading-profile editing and speech requests. No upload studio or document extraction implementation was found in the baseline. This document does not assert native import availability. |
| Existing documented requirement | [UC-06/07](../architecture/use-cases-and-scenarios.md) describe upload, native import, and Assisted Mode by default. #63 specifies Open File, Handwriting Snip, and Append Next Snip. #66 specifies crop/rotate and extraction/model selection. |
| Existing contract | [Extraction v1](../contracts/document-extract-v1.schema.json) defines a success response, including pages and reconstructed spans; it is not a request, progress, or error contract. |
| New proposed decision | Explicit processing and reader-handoff actions, a retained prior reader snapshot, and the states below are issue #62 UX proposals for implementation review. “Must” describes the proposed acceptance behavior. |
| Unresolved integration | Limits, cancellation semantics, partial results, annotation/page mapping, and retry metering require owner decisions in section 7. No existing contract is changed here. |

Read with [reconstruction feedback](reconstruction-feedback.md), [EN/RO taxonomy](dyslexic-handwriting-taxonomy.md), and [HCI validation](hci-usability-study-plan.md). Reuse [reading profiles](../contracts/reading-profile.schema.json), [theme tokens](../contracts/color-themes.json), and [existing keyboard conventions](keyboard-navigation-shortcuts.md). Upload/session state is separate from the shared reading profile.

## 2. Shared interaction and data rules

- Start with one file or capture per operation. Multiple-file drop shows “Choose one file at a time”; it must not silently process the first file. Multi-page content inside one file remains supported by the proposed flow. Batch upload is outside this package.
- Keep `currentReader` (document, page, location, preferences, user reconstruction decisions) separate from `pendingImport`. Validation, preview, processing, and results do not replace the reader. A deliberate **Open in reader** commits the pending result. This prevents a failed import from destroying useful content.
- Selecting/capturing a replacement stops existing speech to avoid unrelated narration during import; text/location remain. Returning does not autoplay. Opening an ordinary file chooser and canceling it leaves playback unchanged until a file is actually selected; starting a screen capture stops speech before the overlay appears.
- Retain the original selected bytes in session memory while previewing; crop/rotation creates a derived input. Do not edit the user's source file. Do not store document content in profile sync, analytics, local storage, or a service-worker cache by default.
- A new input or changed extraction settings creates a new pending operation. A late response from a canceled/superseded operation must never replace a newer result. Disable duplicate submission while that operation is pending; leave Cancel and the existing reader available.
- Prefer clear verbs and one primary next action per state. Use factual, supportive copy (“We couldn't read this file”), not a judgment about handwriting. Explain unavailable actions beside the control, not solely in a tooltip.
- File byte size, MIME validation, and processing limits are authoritative on the server. Client checks provide early feedback only. Never infer a permitted format solely from its extension.
- Respect reduced motion: static status text is sufficient. Show a determinate progress value only when the service supplies trustworthy progress; otherwise show a stage such as “Reading your document…” without a fabricated percentage or ETA.

## 3. Web document/photo flow

### 3.1 Select and validate

The entry surface contains a heading, brief privacy/service explanation, drop area, and a visible **Choose file** button backed by a labeled native file input. Dragging and browsing invoke the same validation path. Tab does not need to stop on the decorative drop area. Do not navigate away when a file is dropped inside it.

#66's requested formats are `.png`, `.jpg`, `.webp`, `.pdf`, `.docx`, and `.txt`. Show only the formats the integrated build actually accepts. Do not add a numeric upload limit to user-facing copy until #67 confirms it. Display filename, type, and size after selection; associate errors with the file input using an accessible description. An invalid selection never enters processing.

Keyboard sequence: Choose file → native chooser → return to Choose file after selection/cancel. Announce a successfully selected file and that preview is ready; **do not steal focus** after an asynchronous update. A “Continue to preview” link/button may move focus to the preview heading on explicit activation. After a drop, keep current focus and announce the same result.

### 3.2 Preview and options

Show an image thumbnail or supported document/text preview. When inline preview is unavailable, show file details and “Preview unavailable; you can still process this supported file.” A preview rendering limitation is different from an extraction failure. Do not require a PDF viewer or document-rendering dependency solely for this specification.

For supported images, offer Rotate left/right, Crop, and Reset image. Crop must have an equivalent non-drag operation: a named crop dialog with labeled left/top/width/height numeric controls, named increment/decrement buttons usable by a single pointer, bounds validation, preview, Apply crop, and Cancel. Closing it restores focus to Crop. Implementers may choose another demonstrably equivalent keyboard and single-pointer method; drag-only crop cannot pass acceptance. Rotation is expressed in text as well as visually. Reset uses the original session bytes.

Show an extraction-mode select using #66's labels: Auto-Detect, Printed Document, Dyslexic Handwriting ML. Defaults: Auto-Detect; language selection remains explicit, not inferred from disability or user identity. Place CRNN/TrOCR comparison in a collapsed **Advanced options** section for handwriting, because the model choice is technical. Do not imply that either model is more accurate without evaluation. Unsupported options must explain their unavailability. Request enum/field names remain an API decision.

Present **Read document**, **Choose another file**, and **Back to current reader** (when one exists). Read document initiates remote processing only after the user can see that the file will be sent for extraction. Local `.txt` preview proposed by #66 may avoid upload; label the actual processing location truthfully.

### 3.3 Processing, result, and recovery

Keep the submitted filename and mode visible while processing. Put progress in a persistent polite status region (`role="status"` on web); apply busy state only to the updating result region, not the entire application. Routine updates do not move focus. Avoid repeated announcements of identical stages.

On success announce “Document ready. N pages available.” Keep focus where the user left it. Provide **Review result** to move to the result heading, then **Open in reader** to commit. Reader handoff moves focus to the named reader heading/current page; it preserves the reading profile and does not start speech automatically. If the initiating control is removed, place focus on the result heading when that removal occurs rather than leaving focus on the page body.

Results use the [reconstruction rules](reconstruction-feedback.md). Display “Demonstration result” for a mock response; never present sample text as extracted content. If no reconstruction is available, show the available transcription with an explanation and no invented suggestions.

## 4. Native workflows — handoff to #63

### 4.1 Open File

Use the native menu/toolbar action **Open File** and #63's documented `Ctrl+O` proposal. This does not register or change a shortcut in this repository. Open a standard accessible file dialog with supported file filters and a named Cancel action. Native Tab, arrows, Enter, and Escape retain their platform behavior.

Cancel returns to the invoking control, retaining the current reader. On selection, route supported local `.txt` through the offline path documented by #63; other formats use verified local capabilities or explicit remote processing. Do not promise offline PDF/handwriting support merely because a file dialog opens.

Use the same preview, validation, processing, and result states as web. If a reader exists, result handoff offers a labeled **Replace current document / Append to current session** choice, defaulting to Replace unless the explicit Append Next Snip setting applies. The visible choice and **Open in reader** action together authorize replacement; no additional confirmation is needed for transient reading content. They do not authorize altering a source file. Failed or canceled operations leave the existing reader intact.

Append is a proposed client-session operation: retain existing pages, add the new segment at the end, and focus its first page after handoff. Keep segment/source boundaries internally so a new response's offsets are not interpreted as offsets in the old document. Do not pretend that the current API supports document merging. If append mapping cannot be implemented reliably, explain that it is unavailable and offer Replace or return; never silently replace when Append was chosen.

### 4.2 Handwriting Snip

Expose **Handwriting Snip** through toolbar/menu/tray entry points; #63 proposes `Ctrl+Shift+H`. Before entering capture, retain the previous window, focused control, reader location, and append selection. Stop speech. Explain that handwriting processing may send the selected image to a service.

The selection overlay must identify its purpose and offer Escape to cancel. A keyboard rectangle selection is a proposed native capability, not verified here: visible instructions, arrow movement/resizing with a discoverable modifier, Enter to confirm, and Escape to cancel would require #63 implementation and UIA testing. Until available, expose **Open handwriting image** as a keyboard-accessible alternative route to the same processing/review result. Record the missing keyboard capture operation in the audit; file import does not prove that the snipping operation itself is keyboard-accessible.

After selecting a region, show a preview with **Use capture**, **Capture again**, and **Cancel**. Focus the preview heading, then provide normal Tab access to the actions. Use capture initiates handwriting processing; selecting a rectangle alone does not silently upload. Capture again replaces only the pending image. Cancel closes the overlay/preview and restores the original window/control, or a named reader fallback if that window no longer exists.

The **Append Next Snip** toggle is explicit, has an exposed checked state, and applies to the next successful handoff. Keep its state visible throughout preview/result. A failed snip does not create an empty appended page. Recovery offers another capture or file selection while preserving the previous reader. These are specifications for #63, not claims about its current build.

## 5. Multi-page behavior

The following assumes an agreed page mapping; see integration questions. Show a named navigation region with **Previous page**, **Page X of Y**, **Next page**, and a labeled page-number field with **Go** for longer documents. A single page displays “Page 1 of 1” without unnecessary navigation controls.

- Standard Tab/Shift+Tab and Enter/Space operate controls; do not capture global arrow keys or browser navigation shortcuts. Page Up/Down scroll a focused reading area. Validate Go against actual available page numbers, describe errors, and retain the entered value for correction.
- At boundaries, buttons are visibly and programmatically unavailable. To avoid losing focus when the activating Next/Previous reaches a boundary, a web implementation may use `aria-disabled` and suppress activation while retaining focus. Native controls must choose an equivalent predictable focus target if disabled controls leave the focus order.
- After a page change, keep focus on the navigation action, announce “Page X of Y,” and expose the new page heading for ordinary reader navigation. A user-invoked **Read page** or **Go to page content** moves focus to that heading. Never put the entire page text in the status announcement.
- Keep a per-page text location/scroll anchor, not merely a pixel coordinate, across page revisits and mode changes where mapping permits. If an exact location cannot be mapped, return to that page's beginning and announce the fallback once.
- Changing page stops current speech and clears its highlights. The user starts speech for the new page explicitly. No cross-page autoplay is proposed. Long-page chunking follows the speech limits in the reconstruction specification.
- User reconstruction decisions persist per immutable source response and page/segment. Page navigation does not rerun ML or reset those decisions.
- **Partial success is conditional.** The current schema has no page-error/status structure. Do not manufacture an error from an empty page or invent omitted page numbers. Only when #67 provides explicit per-page outcomes may the UI say “2 of 3 pages ready,” retain the original numbering, show a named unavailable-page placeholder, and offer retry for that page if supported. Otherwise preserve the old reader and explain that complete processing could not finish. Do not claim a partial document is complete.

## 6. State and recovery matrix

All rows are proposed UX handling, not asserted backend error codes. Match server categories only through an agreed adapter. **R** = preserve currentReader; **P** = retain pending file/settings/usable result in session memory where safe. “Status” means one polite announcement. “Alert” means one concise failure announcement; do not also repeat it through a second live region. Error summaries receive focus only after a user-submitted validation failure or when the focused control is removed. Asynchronous failures normally retain focus and announce.

| State / trigger | Visible UI and announcement | Actions | Focus / keyboard | Recovery and preservation | Dependency / owner |
| --- | --- | --- | --- | --- | --- |
| Idle / entry | Choose or drop a file; no automatic announcement | Choose file; return to reader | Normal Tab sequence | R; no pending content | #66 / #63 |
| Validating / file chosen | “Checking file…” status if perceptible | Cancel selection | Keep entry focus | R/P; no extraction yet | Client #66/#63; authoritative #67 |
| Ready / valid file | Filename, preview, options; “Preview ready” status | Read document; crop/rotate; replace selection; back | Explicit Continue to preview; native controls | R/P; no remote request until confirmed | #66/#63; capabilities #67 |
| Uploading / confirmed remote input | “Sending file…” status; real byte progress only if available | Cancel; return to reader | Keep focus; submission cannot repeat | R/P; cancellation rules below | #66/#63 transport; #67 |
| Processing / service accepted | “Reading your document…” status | Cancel; return to reader | Keep Cancel reachable; busy result only | R/P; await current operation | #67/#64, clients |
| Ready result / successful response | Page count; “Document ready” status | Review result; Open in reader; discard result | Review moves to heading; handoff to reader heading | R until explicit commit; P retained until replaced/discarded | #66/#63; #67 mapping |
| Partial / explicit page outcomes only | “Some pages are ready”; counts and unavailable pages; status | Review ready pages; retry failed page if supported; back | Page controls retain focus; placeholder named | R/P; no invented completion or numbering | BLOCKED on outcome contract #67; clients |
| Unsupported / type rejected | “This file type isn't supported. Choose a supported file.” Alert | Choose another; back | Associate error with input; summary after submit | R; discard invalid pending bytes when replaced | #67 policy; #66/#63 copy |
| Too large / authoritative limit exceeded | “This file is too large”; show confirmed limit only. Alert | Choose smaller file; back | Error summary/input link | R; no automatic repeated upload | #67 limits; clients |
| Corrupt/unreadable/protected / explicit failure | “We couldn't open this file. Try another copy.” Add protection-specific advice only if known. Alert | Choose another; back | Retain focus; named error details | R/P; never infer corruption from a generic timeout | #67 classification; clients |
| No text / explicit empty extraction outcome | “No text was found. Try a clearer image or another mode.” Status | Adjust preview; change mode; retry; back | Explicit Edit preview returns to its heading | R/P; do not replace reader with empty text | #64/#67 semantics; clients |
| Network / connection unavailable | “Connection unavailable. Your current reading is still here.” Alert | Retry; back; supported local option | Keep focus; local option is a real button | R/P; don't claim browser speech is always offline | Clients; #67 availability |
| Timeout / operation exceeded agreed deadline | “Processing took too long. Your current reading is still here.” Alert | Retry after outcome policy; back | No automatic focus jump | R/P; outcome may be unknown; no new charge promise | #67 timeout; #68 reconciliation |
| Service unavailable / confirmed outage | “The reading service is unavailable. Try again later.” Alert | Retry; back; supported local option | Standard button activation | R/P; no invented retry countdown | #67/#64; clients |
| Rate limited / confirmed temporary limit | “Too many requests. Please wait before trying again.” Alert | Back; Retry when allowed | Explain disabled Retry; announce once when available | R/P; use service retry time only if supplied | #68/#67 |
| Quota exhausted / confirmed allowance outcome | “Your cloud allowance is used up. Your current reading remains available.” Alert | Back; supported local option; usage link if available | Do not force sign-in or purchase | R/P; no fabricated remaining balance/reset date | #68; #67 adapter |
| Canceled / Cancel activated | “Canceled. Your previous reading is unchanged.” Status | Resume preview; choose another; back | Focus initiating preview/entry control; restore native context | R/P until discard; ignore late responses | Clients; server cancel/charge outcome #67/#68 |
| Invalid response / mapping or schema unusable | “We couldn't display this result safely.” Alert | Back; retry when appropriate | Retain focus; reachable explanation | R; never apply unreliable annotations; retain safe P only | #67/#64 contract; clients validate |

**Retry policy:** retry the same logical operation with the same idempotency key only after #68 defines and implements that contract, retention period, and payload rules. Changed input/settings are a new operation. Until then, explicit user retry is allowed only with honest outcome messaging; do not automatically loop or promise “not charged.” Cancel stops client waiting and aborts transport where possible; it does not prove server cancellation or quota rollback. Returning to the reader cancels the pending operation under these same rules. Discarding pending input releases its previews/object URLs; current reader content remains until replaced or explicitly cleared.

## 7. Integration questions and ownership

| Question ID | Decision needed before dependent integration | Owner / safe interim behavior |
| --- | --- | --- |
| UQ-01 | Multipart field names, MIME list, extension aliases, mode/model/language values; actual limits. UC-06 mentions 15 MB, but no endpoint enforces it in the baseline. The schema's 500-page cap is not a processing guarantee. | #67 with #64; mock UI labels documented assumptions, not production promises. |
| UQ-02 | Meaning of `pages[].text`, page-to-global ranges, DOCX/TXT pagination, empty-page semantics, numbering/count invariants, partial failures. | #67/#64; do not guess page boundaries by splitting whitespace. |
| UQ-03 | Progress, timeout, cancellation, retry identity, retry delay and quota reconciliation. | #67/#68; indeterminate stages and preserved reader. |
| UQ-04 | Original/reconstructed offset units, stable annotation identity, append segment mapping. | #64/#67 with clients; see reconstruction handoff. |
| UQ-05 | Extraction retention, temporary processing, provider use, speech cache retention and actual deletion behavior. | #67/#64/#68; no blanket “nothing is stored” claim. |
| UQ-06 | Keyboard region-selection implementation and native focus/UIA exposure. | #63; file alternative plus an explicitly unverified snip audit item. |
| UQ-07 | #67 names #68 as FastAPI owner in one dependency paragraph, while #64 owns ML. | Owners clarify; this document uses #64 for ML and #68 for usage. Existing issue text is not edited. |

Data ownership: #64 produces transcription/candidates and provenance; #67 validates/routes and defines transport outcomes; #68 owns authoritative metering; #63/#66 own temporary UI state, rendering and user decisions. Do not write user decisions back to training data implicitly. UI decisions need no shared profile-schema extension.

Existing-spec discrepancies are preserved: earlier [desktop wireframes](desktop-reader-wireframes.md) describe Floating/Focus modes and some mockups show separate Read/Pause or Apply actions. This package adds import flows without redefining those controls. Standalone/In-Situ/Sidecar naming belongs to #61 and the study protocol; no equivalence between older mode names is assumed.

## 8. Acceptance and verification

These are specification acceptance targets for downstream builds. **All runtime checks below are NOT TESTED.** Use the [study evidence templates](hci-usability-study-plan.md) to record actual outcomes.

| Requirement ID | Observable acceptance | Verification method / owner |
| --- | --- | --- |
| U62-01 | Browse and drop produce the same validation/result; multiple-file input is explained; no action requires dragging alone. | Keyboard/pointer walkthrough with same files; #66. |
| U62-02 | Every matrix outcome has visible copy, one announcement, recovery action, focus rule, and data rule. | State-fixture walkthrough for every row, including late responses; #66/#63/#67. |
| U62-03 | Native chooser cancel and snip cancel restore context without replacing text; unimplemented keyboard capture is disclosed. | Windows keyboard/UIA walkthrough; #63. |
| U62-04 | Selecting, failing, canceling, and retrying an import retain previous text, page, preferences and decisions until handoff. | Compare before/after snapshots; #66/#63. |
| U62-05 | Crop/rotate have named keyboard controls, reset and cancellation; preview failure is distinct from extraction failure. | Keyboard-only image and document fixtures; #66. |
| U62-06 | Navigation handles one page, boundaries, invalid Go, revisits, and mapped partial outcomes without misleading page counts. | Single/multi-page and explicit failure fixtures; #66/#63/#67. |
| U62-07 | Page/handoff changes never autoplay and never retain speech highlights for different text. | Start speech, navigate/commit, inspect audio/highlights; #66/#63. |
| U62-08 | Rapid double-submit, cancel, new input and out-of-order replies cannot overwrite the active reader or create duplicate client submissions. | Controlled response-order tests; clients with #67/#68. |
| U62-09 | Privacy, supported formats/limits, mock identity and offline claims match actual build capabilities. | Compare UI strings to configured services and retention behavior; all owners. |
| U62-10 | Append adds a source segment only on successful explicit handoff; failed/canceled append keeps existing pages and numbering intact. | Two inputs plus failing third input; #63/#67. |

## 9. Wireframe equivalents

![Web upload states: selection, preview, processing, reader handoff and recoverable connection failure.](wireframes/upload-studio-flow.svg)

The web sheet reads left-to-right, then top-to-bottom: choose/drop → inspect preview and mode → confirm processing → review a paginated result → explicitly open it in the reader. A separate failure panel retains the pending filename and offers Retry/Back. Focus outlines indicate keyboard location, not reconstruction or error severity. The example three-page result is illustrative, not an extracted real document.

![Native import states: Open File and Handwriting Snip converge on a preview, with cancellation and append/replace handoff.](wireframes/desktop-import-handwriting-flow.svg)

The native sheet shows a file chooser route and capture route, both reaching confirmation. The capture overlay offers Escape and an image-file alternative; preview precedes remote processing. The final result shows the append/replace decision and return path to the prior reader. These static mockups neither implement native dialogs nor prove keyboard capture support.
