| # | Query | Physical design feature | Without (ms) | With (ms) | Speed-up | Pages read without -> with |
|---|---|---|---|---|---|---|
| Q1 | Latest health assessment of one customer (quote pricing) | B-tree (CustomerID, AssessmentDate DESC) INCLUDE + clustering | 6.19 | 0.131 | 47x | 1,780 -> 19 |
| Q2 | All policies where a customer is the insured | Covering index on ContractingPartyInRole(CustomerID, Role) | 7.05 | 0.070 | 101x | 1,173 -> 7 |
| Q3 | Invoices + lines of one billing account (billing screen) | Hash partitioning (8) on BillingAccountID | 0.64 | 0.356 | 1.8x | 78 -> 138 |
| Q4 | 2025 assessments with 2+ chronic diseases (risk report) | Range partitioning by AssessmentDate | 5.84 | 0.249 | 23x | 1,801 -> 37 |
| Q5 | Customer risk snapshot with regional benchmark | Materialized view mv_customer_risk_snapshot | 7.23 | 0.072 | 100x | 405 -> 6 |
| Q6 | State-level diabetes rates for Power BI map | Materialized view mv_regional_risk_summary | 1.31 | 0.060 | 22x | 61 -> 4 |
| Q7 | Clinical notes search: 'Cardiovascular' | GIN index on generated tsvector | 18.05 | 0.567 | 32x | 4,327 -> 99 |
| Q8 | Open quotes expiring in the next 7 days | Partial index on open quotes | 3.81 | 0.502 | 7.6x | 736 -> 85 |
| Q9 | Unpaid invoices past due (dunning job) | Partial index Invoice(DueDate) WHERE PaidDate IS NULL | 4.01 | 0.467 | 8.6x | 708 -> 48 |
