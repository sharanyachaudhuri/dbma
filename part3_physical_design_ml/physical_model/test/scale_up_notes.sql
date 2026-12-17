-- Scale the clinical-note catalog to ~60k rows (several notes per customer)
-- so the GIN full-text index can be measured at a realistic size.
INSERT INTO health.Unstructured_Medical_Document
  (CustomerID, DataLakePath, FileFormat, FileSizeBytes, ContentHash, MedicalSpecialty, DocumentTitle, Description, DocumentDate)
SELECT (g % 50000) + 1,
       'abfss://datalake@insdl.dfs.core.windows.net/silver/clinical-notes/SCALE-' || g || '.txt',
       'txt', 1500, encode(sha256(('scale' || g)::bytea), 'hex'),
       (ARRAY['Orthopedic','Gastroenterology','Neurology','General Medicine','Nephrology','Psychiatry / Psychology','Dermatology','Urology'])[1 + g % 8],
       'Follow-up note ' || g, 'Routine follow-up visit, stable condition, plan reviewed with patient.', DATE '2025-01-01' + (g % 600)
FROM generate_series(1, 60000) g;
UPDATE health.Unstructured_Medical_Document SET MedicalSpecialty = 'Cardiovascular / Pulmonary', DocumentTitle = 'Cardiology consult'
WHERE DocumentID % 400 = 0;
ANALYZE health.Unstructured_Medical_Document;
