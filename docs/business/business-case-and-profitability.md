# Dyslexia Reader business plan

**Decision for the next semester, 3 December 2026.** Start with Romanian university students who receive scanned lecture materials in Romanian and English. Keep the offline reader free. Test whether a faculty or accessibility office will pay for a supported pilot, then whether students will pay for occasional cloud processing. All prices, demand estimates and budgets below are proposals. No customer commitment or grant award is assumed.

The team will never sell student documents, screenshots or reading histories or use them for ad targeting. Cloud processing is an explicit choice. This plan supports MSP issues #8 and #60.

## What the first customer buys

A student opens a scanned handout, selects a paragraph and reads it in a preferred layout or listens using local speech. This gives the team a task to demonstrate on a real course page. The Windows repository contains the capture and reader implementation. macOS has an initial English OCR implementation. Full macOS and Linux workflows, cloud handwriting recognition and institutional administration are roadmap items. Publish a tested platform and release alongside each advertised capability.

| Offer | Payer and reason to buy | Proposed price and delivery |
| --- | --- | --- |
| Offline reader | Students can try it through a course or student society and use it without an account. | EUR 0. Keep local capture, printed OCR, reading preferences and local speech free. Allow participants to use their own material locally. |
| Supported campus pilot | A faculty, accessibility office or library buys a defined trial before committing to an annual licence. | Test EUR 500 for 8 weeks and up to 25 participants. Include staff onboarding, two support sessions and an aggregate evaluation. Agree on the supported OS, deliverables, data handling and renewal decision with the buyer before launch. |
| Campus renewal | The department pays for onboarding, support and a pooled cloud allowance across a cohort. | Test EUR 2.50 per seat per month with a 50-seat minimum, billed annually (EUR 1,500). Quote only capabilities the team can deliver. Size the pool after measuring pilot usage. |
| Individual Pro | A frequent user wants cloud voices, handwriting transcription or settings across devices. The pilot determines which feature justifies payment. | Test EUR 5.99/month. Keep EUR 49/year as a pricing experiment. Offer a capped, one-time cloud sample once metering works. Test an exam-period prepaid pack if students only need cloud features intermittently. |
| Exam-session top-up | A student needs Neural2 voices or handwriting OCR only during exam weeks or thesis preparation without a recurring subscription. | Test EUR 4.99 one-off for 60 days capped at 500,000 cloud TTS characters and 50 handwriting pages (hard-capped via quota metering #68). |
| Practitioner plan (*Logopezi* / tutoring clinics) | A speech therapist or special-education tutor wants one web console to configure presets via Share Codes for multiple student clients and convert scanned worksheets. | Test EUR 19/month per practitioner seat (includes up to 20 offline client share codes + clinic worksheet conversion quota). |
| K-12 high-school offline pack | A high school (*liceu*) equips a computer lab for Romanian and English exam prep without per-seat cloud billing. | Test EUR 350/year per school lab (up to 30 Windows PCs using the offline installer #72, local EN/RO OCR and local voices). |
| Course-pack accessibility remediation | A faculty or publisher needs legacy scanned PDFs converted into searchable, readable packs under EU accessibility rules (Directive 2019/882). | Test EUR 150–350 per course pack (batch OCR/cleanup + optional cached audio via #67/#64), scoped by page count and delivery turnaround. |

**First sale.** Lucian and the UX lead recruit 6–8 volunteers through a course or student society and run a two-week discovery study. Ask one accessibility coordinator to introduce the person who can approve a purchase. Present the demo and a one-page pilot quote. Ask which budget would pay, who can sign, which entity can invoice and what evidence the buyer needs to renew. A signed pilot order, payment and renewal are separate milestones. A local sponsor (e.g. a Cluj tech employer via an *Inclusive Faculty Cohort* sponsorship at EUR 1,200/semester for up to 100 capped student allowances) could also purchase a cohort for a faculty that has no pilot budget. Agree a price and sponsor deliverables without giving the sponsor access to student documents.

**Additional revenue validation notes:**
- **Why capped exam packs fix the annual margin risk:** Because `EUR 4.99` prepaid packs hard-cap variable consumption via `#68` before cloud speech exceeds revenue (worst-case 500,000 uncached WaveNet characters = `EUR 1.85` raw TTS cost, leaving `EUR 3.14` before tax/fees; mixed or cached usage leaves even more), they avoid the negative `EUR -0.36/month` outcome seen on heavy uncached annual usage.
- **Why Practitioner & K-12 tiers raise blended margin:** Reading happens on the students' free offline desktop clients while the clinic (`EUR 19/month`) or school (`EUR 350/year`) pays for preset management, packaging, and support — keeping cloud TTS cost near zero per active reader.

**Illustrative first-year sales.** Two paid pilots at EUR 500, one subsequent 12-month campus contract at EUR 1,500, five clinic practitioner subscriptions at EUR 19/month for six months (EUR 570), two high-school lab licences at EUR 350 (EUR 700), 20 individual monthly subscribers for six months (EUR 718.80) and 40 prepaid exam packs at EUR 4.99 (EUR 199.60) total **EUR 4,688.40** in contract and subscription value (and EUR 5,888.40 if one CSR semester sponsorship closes). This assumes distinct paid periods and excludes grants. Track cash collection dates, taxes, refunds and delivery costs before using this as an operating budget.

## Cost to serve and pricing decisions

Google lists WaveNet at USD 4 and Neural2 at USD 16 per million characters above the respective free allowances. Record actual characters sent, voice family and cache hits. Count provider free usage at the project level. The scenarios below use a planning exchange rate of EUR 0.925 per USD and assume the provider's free allowance is exhausted. [Google Cloud TTS pricing](https://cloud.google.com/text-to-speech/pricing)

| Monthly scenario | Billable characters and mix | Speech cost | Amount left after speech |
| --- | --- | ---: | ---: |
| Monthly, regular use | 180,000 requested, 30% served from cache. Half of the remaining 126,000 characters use each voice family. | EUR 1.17 | EUR 4.82 of EUR 5.99 |
| Monthly, exam usage | 300,000 uncached Neural2 characters | EUR 4.44 | EUR 1.55 of EUR 5.99 |
| Annual, same exam usage | 300,000 uncached Neural2 characters | EUR 4.44 | EUR -0.36 of EUR 49/12 |
| One-time trial cohort | 100 people each try 1,000 uncached Neural2 characters | EUR 1.48 total | Acquisition expense for the cohort |

Amounts left after speech must still cover applicable tax included in the selling price, payment fees, handwriting compute, storage, bandwidth, trial costs and support. Before setting allowances, Andrei measures compute time and cost per 100 pages. The backend owner measures the voice mix and cache hits. Lucian records support hours per campus and the cost of acquiring a paying account. Use service costs and agreed support hours to quote an institutional pilot. For example, a EUR 500 pilot with 8 staff hours budgeted at EUR 25/hour and EUR 50 of cloud and delivery expenses leaves EUR 250 before tax and overhead. Each input is a hypothesis to replace with observed figures.

**Break-even.** Divide monthly fixed costs by contribution per paying customer and round up. The earlier lean infrastructure estimate of EUR 48/month and assumed contribution of EUR 3.56 imply 14 paying subscribers to cover infrastructure alone. Keep the EUR 150/month higher-capacity scenario as a separate estimate. Recalculate both from pilot invoices and measured usage. Include team time, customer acquisition and ongoing maintenance in a second, fully costed result. Defer the annual allowance until the high-usage case covers variable costs.

## Funding the pilot and product development

| Route and status on 3 December 2026 | Funding and eligibility | Action and use of funds |
| --- | --- | --- |
| Erasmus+ 2027 Cooperation Partnerships in higher education (KA220-HED), published call | Consortium grant of EUR 120,000, 250,000 or 400,000. At least three organisations from three different EU or associated countries. Participating higher-education institutions in those countries need a valid Erasmus Charter for Higher Education. National-agency deadline for this route is 9 March 2027 at 12:00 Brussels time, 13:00 in Romania. | Ask a faculty sponsor and UBB's Erasmus office whether UBB would coordinate and can identify partners in two other eligible countries. Propose a bilingual accessible-reading study, staff training, reusable teaching materials and evaluation across campuses. Agree the team's role, budget, co-financing and dissemination terms with the coordinator. The award funds consortium activities. [2027 guide](https://erasmus-plus.ec.europa.eu/erasmus-programme-guide) · [Rules and funding](https://erasmus-plus.ec.europa.eu/programme-guide/part-b/key-action-2/cooperation-partnerships) |
| FIX Cluj, 2026–27 intake closed | UBB announced teams of 2–5 people aged 16–26 who study, work or live in Cluj-Napoca. The listed stage ceilings were EUR 3,000, 12,000 and 35,000, subject to successive selection. The published application deadline was 25 September 2026. | Monitor the next announced intake. Check the rules for the proposed applicant group and agree with the nine-person course team who can represent the project and use its code. A future proposal could fund accessibility testing, port validation and a cost benchmark. [UBB announcement](https://entrepreneurship.centre.ubbcluj.ro/?p=2412) |
| Sponsored pilot, direct outreach | A local employer, foundation or alumni sponsor purchases a defined cohort pilot. Amount and terms depend on a signed agreement. | Offer the same EUR 500 pilot to one sponsor and one campus partner. Specify learner access, staff support and an aggregate outcomes report. Record a sponsor-funded pilot separately from campus-paid demand. |

**Funding decision.** Use customer payments to test demand and cover recurring delivery. Use restricted grants for the agreed development, training and evaluation work. Budget grant income at zero until an award is signed. Assign each cost to a single funding source. If a university cannot coordinate the application, continue the local pilot and revisit the grant with a committed partner.

## Evidence for the next decision

| Owner | Evidence to collect | Decision |
| --- | --- | --- |
| Lucian and UX lead | Observe 6–8 students using their usual method and the reader on a real page. Record unaided completion, time, errors and voluntary reuse on a second document in two weeks. Keep only the study data participants agreed to share. | Suggested pilot target: at least four return for a second document and one budget owner agrees to review a priced proposal. Record the reasons when people stop. |
| Andrei and platform owner | Measure transcription error on held-out Romanian and English handwriting, time to correct the output, cost per page and cloud speech cost by voice. | Pick a cloud feature and allowance only if users value it and the high-usage scenario covers its costs. |
| Lucian and campus contact | Named buyer, purchasing route, draft pilot scope, hours spent and a renewal decision date. | Count revenue when earned under the agreed terms. Track signed contracts, cash receipts, pilot-to-renewal rate and contribution after support separately. |
| Lucian and faculty sponsor | Erasmus lead, two eligible partner countries, proposed responsibilities and indicative budget by January 2027. | Proceed with the grant application only if the partners can deliver the educational project. |
