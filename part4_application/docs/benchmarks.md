| Area | Before | ms | SQL | After | ms | SQL | Speed-up |
|---|---|---:|---:|---|---:|---:|---:|
| ORM loading: 200 customers + 3 relations | lazy (N+1) | 242.4 | 601 | selectinload | 15.9 | 4 | x15.3 |
| Pagination: page at row 7,000 | OFFSET 7000 | 1.0 | 1 | keyset (id > last) | 0.4 | 1 | x2.6 |
| Underwriting queue (1,872 referred quotes) | live join + 2 subqueries | 17.8 | 1 | materialized view | 5.0 | 1 | x3.6 |
| Dashboard: risk tiers of all customers | DISTINCT ON over scores | 2.5 | 1 | mv_customer_risk_snapshot | 1.1 | 1 | x2.2 |
| Write 2,000 assessments | session.add + flush per row | 676.6 | 2000 | bulk insert(executemany) | 139.0 | 1 | x4.9 |

### customer_search
```
Limit (actual rows=25 loops=1)
  ->  Index Scan using customer_pkey on customer (actual rows=25 loops=1)
        Filter: ((custlastname)::text ~~* '%ilson%'::text)
        Rows Removed by Filter: 1043
Planning Time: 0.863 ms
Execution Time: 0.888 ms
```
### latest_assessment
```
Limit (actual rows=1 loops=1)
  ->  Merge Append (actual rows=1 loops=1)
        Sort Key: health_risk_profile.assessmentdate DESC
        ->  Index Scan using health_risk_profile_2023_customerid_assessmentdate_bmi_smok_idx on health_risk_profile_2023 health_risk_profile_1 (actual rows=0 loops=1)
              Index Cond: (customerid = 3719)
        ->  Index Scan using health_risk_profile_2024_customerid_assessmentdate_bmi_smok_idx on health_risk_profile_2024 health_risk_profile_2 (actual rows=0 loops=1)
              Index Cond: (customerid = 3719)
        ->  Index Scan using health_risk_profile_2025_customerid_assessmentdate_bmi_smok_idx on health_risk_profile_2025 health_risk_profile_3 (actual rows=0 loops=1)
              Index Cond: (customerid = 3719)
        ->  Index Scan using health_risk_profile_2026_customerid_assessmentdate_bmi_smok_idx on health_risk_profile_2026 health_risk_profile_4 (actual rows=1 loops=1)
              Index Cond: (customerid = 3719)
        ->  Index Scan using health_risk_profile_2027_customerid_assessmentdate_bmi_smok_idx on health_risk_profile_2027 health_risk_profile_5 (actual rows=0 loops=1)
              Index Cond: (customerid = 3719)
        ->  Index Scan using health_risk_profile_old_customerid_assessmentdate_bmi_smoke_idx on health_risk_profile_old health_risk_profile_6 (actual rows=0 loops=1)
              Index Cond: (customerid = 3719)
Planning Time: 0.957 ms
Execution Time: 0.044 ms
```
### keyset_page
```
Limit (actual rows=25 loops=1)
  ->  Index Only Scan using customer_pkey on customer (actual rows=25 loops=1)
        Index Cond: (customerid > 7000)
        Heap Fetches: 0
Planning Time: 0.035 ms
Execution Time: 0.017 ms
```
### quote_by_key
```
Append (actual rows=1 loops=1)
  Subplans Removed: 18
  ->  Index Scan using quote_2026_12_pkey on quote_2026_12 quote_1 (actual rows=1 loops=1)
        Index Cond: ((quoteid = 2) AND (quotedate = CURRENT_DATE))
Planning Time: 1.143 ms
Execution Time: 0.020 ms
```
### uw_queue_mv
```
Sort (actual rows=1 loops=1)
  Sort Key: quotedate, quoteid
  Sort Method: quicksort  Memory: 25kB
  ->  Seq Scan on mv_underwriting_queue (actual rows=1 loops=1)
Planning Time: 0.066 ms
Execution Time: 0.019 ms
```