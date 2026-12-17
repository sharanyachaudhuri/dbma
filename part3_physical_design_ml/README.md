# CSCI-GA 2433 Project Part III - Chaudhuri & Thuong

| File / folder | Contents | Report section |
|---|---|---|
| chaudhuri_thuong_p3_report.docx | The Part III report | all |
| physical_model/ | PostgreSQL 16 physical design: run 01 to 06 in order. deploy_azure.sh creates an Azure Database for PostgreSQL Flexible Server and runs them. | 2.1-2.6 |
| physical_model/test/ | Benchmark script, results and query plans; loader for the synthetic test data | 2.7 |
| use_cases/ | UML use case diagram and BPMN-style process diagram | 3 |
| ml/Part3_ML_Models_DBS.ipynb | Google Colab notebook: all ML models trained on the Part II data (outputs included) | 4 |
| ml/models/, ml/output/, ml/metrics.json | Trained models (.joblib), customer risk scores, county risk tiers, all metrics | 4 |
| ml/load_scores_to_postgres.sql | Writes the ML scores back into the EDA (ml.Customer_Risk_Score) | 5.2 |
| data/ | The four Part II datasets used to train the models | 4.2 |
| big_data_platform/ | Databricks / PySpark Bronze-Silver-Gold pipeline, its test-run output, reference architecture | 5, 6 |
| data_gen/ | Generator for the synthetic production-scale data used in the benchmarks | 2.7 |

To run the notebook: open it in Google Colab, put the four files from data/ in a Drive folder named Part3_ML_data, then Runtime > Run all.
