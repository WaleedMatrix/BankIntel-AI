# Task 401C financial input inventory

The acquired SBP 2019–2023 reports expose historical institution-level statements. Their source contents were inspected privately. The stock document pipeline rejected both artifacts at its resource limits, leaving **zero normalized real observations** and zero authorized evidence blocks. The table below records candidate fields seen on the originals for the Task 402 handoff. [Batch results](sbp-401c-research-batch.md)

## A. Synthetic borrower inputs

Task 401 remains the validated commercial-borrower baseline. Its 30 fictional customers have 60 versioned snapshots, and 36 facilities record contractual amounts and scheduled servicing under explicit periods. For complete eligible snapshots, the corpus supplies base inputs for gross and net margins, debt-to-equity, current ratio and interest coverage, subject to approved conventions. Quick assets, cash available for debt service, and comparable individual income require additional evidence. No Task 402 calculation was performed. [Synthetic field and validation definitions](banking-domain-data-validation.md)

## B. Real institution-level leads from the acquired SBP original

The Banks chapter has 39 physical pages. Independent local PDFium reference checks found the 2019 and 2023 endpoints together on 38 pages, physical pages 2–39. Printed bank headers independently located National Bank of Pakistan (p. 11), Allied Bank (p. 17), Habib Bank (p. 25), MCB Bank (p. 28), Meezan Bank (p. 30) and United Bank (p. 35). These are associations with visible headings at known physical coordinates. Field and year-to-cell associations still require admitted extraction and source review.

| Candidate field found in original | Definition or use boundary | Source coordinate and coverage |
| --- | --- | --- |
| Total assets | Published balance-sheet assets | Banks chapter, physical pp. 2–39 |
| Total liabilities | Published liabilities as reported by the institution | Banks chapter, physical pp. 2–39 |
| Investments | Published investments line | Banks chapter, physical pp. 2–39 |
| Advances | Published advances line. Gross/net basis requires exact row review. | Banks chapter, physical pp. 2–39 |
| Deposits | Published deposit balance. Product and institutional classification require source review. | Banks chapter, physical pp. 2–39 |
| Profit after tax | Published after-tax performance line | Banks chapter, physical pp. 2–39 |
| Cash-flow fields | Published cash-flow statement section. Individual flows need exact row mapping. | Banks chapter, physical pp. 2–39 |

The original pages contain rupee and thousand unit markers. They provide candidate currency and scale information at page level. Exact value, scale, sign, period, audit and position associations remain unverified at row/cell level. No approved real value feeds ratios, screening or decisions. The 30 private numeric probes do not constitute normalized observations. The full report remains an immutable original with zero extracted application pages.

## C. Published banking-sector and economic indicators

The existing inventory contains metadata for quarterly indicators, stability reviews, the EasyData policy target rate and the monthly average PKR per U.S. dollar. No exact EasyData export or eligible sector workbook was captured. Sector values and published regulatory ratios are unavailable as calculation inputs. Use of the 2019–2023 institution-level leads remains distinct from the synthetic borrower workflow. [Per-candidate records](sbp-401c-batch-inventory.json)
