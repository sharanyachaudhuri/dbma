// Part IV final report: node build_report.js -> chaudhuri_thuong_final-project_fa26.docx
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, ImageRun, Table, TableRow, TableCell, WidthType, ShadingType,
  AlignmentType, HeadingLevel, LevelFormat, BorderStyle, PageBreak, Footer, PageNumber, ExternalHyperlink,
} = require("docx");

const P4 = path.join(__dirname, "..", "part4_application");
const P3 = path.join(__dirname, "..", "part3_physical_design_ml");
const SHOTS = path.join(__dirname, "screenshots_cropped");
const SIZES = JSON.parse(fs.readFileSync(path.join(SHOTS, "sizes.json")));
const GITHUB = process.env.GITHUB_URL || "https://github.com/<username>/dbma";
const FONT = "Arial";
const W = 9360; // content width, DXA (6.5 in)

// ---------------------------------------------------------------- helpers
function runs(text, base = {}) {
  // **bold** and `code` inline markup
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: t.slice(1, -1), font: "Courier New", size: 19, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}
const p = (t, opt = {}) => new Paragraph({ children: runs(t), spacing: { after: 120, line: 276 }, ...opt });
const h1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)], pageBreakBefore: true });
const h1nb = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)] });
const h2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const h3 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun(t)] });
const bullet = (t, level = 0) => new Paragraph({ numbering: { reference: "bullets", level }, children: runs(t),
  spacing: { after: 60, line: 264 } });
const numbered = (t) => new Paragraph({ numbering: { reference: "numbers", level: 0 }, children: runs(t),
  spacing: { after: 60, line: 264 } });
const code = (lines) => lines.split("\n").map((l, i, a) => new Paragraph({
  children: [new TextRun({ text: l || " ", font: "Courier New", size: 16 })],
  shading: { type: ShadingType.CLEAR, color: "auto", fill: "F3F4F6" },
  spacing: { before: i === 0 ? 60 : 0, after: i === a.length - 1 ? 140 : 0, line: 240 },
  indent: { left: 120, right: 120 },
}));

let fig = 0, tab = 0;
function image(file, caption, widthPx = 624, size = null) {
  const [w0, h0] = size || SIZES[path.basename(file)];
  let h = Math.round(widthPx * h0 / w0);
  if (h > 740) { widthPx = Math.round(widthPx * 740 / h); h = 740; }
  fig += 1;
  return [
    new Paragraph({ alignment: AlignmentType.CENTER, keepNext: true, spacing: { before: 120, after: 60 },
      children: [new ImageRun({ type: "png", data: fs.readFileSync(file), transformation: { width: widthPx, height: h },
        altText: { title: caption, description: caption, name: path.basename(file) } })] }),
    new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 200 },
      children: [new TextRun({ text: `Figure ${fig}. `, bold: true, size: 18 }), ...runs(caption, { size: 18, italics: true })] }),
  ];
}
const border = { style: BorderStyle.SINGLE, size: 4, color: "BFC7D1" };
const borders = { top: border, bottom: border, left: border, right: border };
function table(header, rows, widths, caption) {
  const total = widths.reduce((a, b) => a + b, 0);
  const cell = (t, i, head) => new TableCell({
    borders, width: { size: widths[i], type: WidthType.DXA },
    shading: head ? { type: ShadingType.CLEAR, color: "auto", fill: "DCE6F2" } : undefined,
    margins: { top: 60, bottom: 60, left: 100, right: 100 },
    children: String(t).split("\n").map((line) => new Paragraph({ children: runs(line, { size: 18, bold: head || undefined }),
      spacing: { after: 0, line: 252 } })),
  });
  const out = [];
  if (caption) {
    tab += 1;
    out.push(new Paragraph({ keepNext: true, spacing: { before: 160, after: 80 },
      children: [new TextRun({ text: `Table ${tab}. `, bold: true, size: 18 }), ...runs(caption, { size: 18, italics: true })] }));
  }
  out.push(new Table({ width: { size: total, type: WidthType.DXA }, columnWidths: widths,
    rows: [new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, i, true)) }),
      ...rows.map((r) => new TableRow({ children: r.map((c, i) => cell(c, i, false)) }))] }));
  out.push(new Paragraph({ spacing: { after: 120 }, children: [] }));
  return out;
}
const shot = (n, caption) => {
  const f = fs.readdirSync(SHOTS).find((x) => x.startsWith(n + "_"));
  return image(path.join(SHOTS, f), caption, 600);
};
const diag = (file, caption, w = 624) => {
  const { execSync } = require("child_process");
  const s = execSync(`python3 -c "from PIL import Image; print(*Image.open('${file}').size)"`).toString().trim().split(" ").map(Number);
  return image(file, caption, w, s);
};

// ---------------------------------------------------------------- content
const body = [];
const add = (...xs) => xs.forEach((x) => (Array.isArray(x) ? body.push(...x) : body.push(x)));

// Title page
add(
  new Paragraph({ spacing: { before: 2400, after: 200 }, alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "Insurance Quote-to-Policy", bold: true, size: 48 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 600 },
    children: [new TextRun({ text: "An ML-driven, workflow-based database application", size: 30 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 120 },
    children: [new TextRun({ text: "Final Project - Part IV: Application, ML Module and Final Reference Architecture", bold: true, size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 800 },
    children: [new TextRun({ text: "CSCI-GA 2433-001 Database Systems, Fall 2026 - Prof. Jean-Claude Franchitti", size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new TextRun({ text: "Sharanya Chaudhuri  (N10873298)", size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 600 }, children: [new TextRun({ text: "Denise Thuong", size: 24 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, spacing: { after: 80 }, children: [new TextRun({ text: "New York University - December 18, 2026", size: 22 })] }),
  new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ text: "Code for Parts I-IV: ", size: 22 }),
    new ExternalHyperlink({ link: GITHUB, children: [new TextRun({ text: GITHUB, style: "Hyperlink", size: 22 })] })] }),
);

// ---------------------------------------------------------------- 0 summary
add(h1("Summary and where each requirement is answered"));
add(p("Parts I to III designed an insurance enterprise data model (EDA), extended it into a hybrid relational, document and data-lake model, and turned it into a PostgreSQL 16 physical design with partitions, indexes, materialized views and five machine-learning models trained on real public data. Part IV puts all of it to work. We built **Quote-to-Policy**, a web application that takes an applicant from registration to an issued, billed policy, prices every quote with the Part III models, and sends risky cases to a human underwriter. Next to it runs an **ML module** that watches the data lake, ingests new structured and unstructured files, re-trains only the models whose data changed, promotes a new version only if it is at least as good and no less fair, and re-scores every member, without manual steps."));
add(p("Everything in this report was run end to end on a local PostgreSQL 16 server. The screenshots in section 6 were taken automatically by a browser script driving the running application; the measurements in section 6.4 were produced by `scripts/benchmarks.py`. The full code for Parts I-IV is on GitHub (link on the title page and in section 9)."));
add(table(["Part IV requirement", "Where", "What we delivered"], [
  ["1. Business use cases for a data-driven app", "Section 2", "12 implemented use cases (UC1-UC12) plus UC14 data refresh, with business rules"],
  ["2. Documented application design", "Section 3", "Architecture, workflow and quote state model, Part IV schema additions, transaction design, page map"],
  ["3. ML module: use Part III models, manage the unstructured pipeline, re-train when data changes", "Section 4", "Watcher + pipeline, transactional data lake, NLP on clinical notes, champion/challenger with a fairness gate, run evidence"],
  ["4. End-to-end app with a connectivity framework (extra credit: ORM)", "Section 5", "FastAPI + SQLAlchemy 2.0 ORM (24 mapped classes) over psycopg 3"],
  ["5. Screenshots, integration, query optimization, denormalization, ORM optimizations", "Section 6", "6 passing end-to-end tests, 17 screenshots, 5 measured optimizations, EXPLAIN plans"],
  ["6. Final reference architecture with principles, framework, methods and governance", "Section 7", "Four-domain architecture under a governance layer; what is implemented vs the cloud target"],
], [2900, 1100, 5360], "Requirement map"));

// ---------------------------------------------------------------- 1 recap
add(h1nb("1. Where Part IV starts from"));
add(table(["Part", "Result we reuse in Part IV"], [
  ["I - Conceptual model", "Enterprise entities: customer, contracting party in role, contract, benefits, premiums, billing, associates and manager contracts (sales hierarchy)"],
  ["II - Hybrid logical model", "Relational core + document data (clinical notes) + data lake zones; health risk profile linked to the customer"],
  ["III - Physical design + ML", "PostgreSQL schemas edm, health, quote, ml, analytics; range/hash/list partitions; trigram and covering indexes; materialized views; recursive agent-upline view; models A-E trained on the medical insurance cost dataset, CDC PLACES, BRFSS and MTSamples clinical notes"],
], [2200, 7160]));
add(p("Part IV runs the Part III DDL unchanged and adds two small scripts (`db/09` and `db/10`, section 3.3). The application maps the existing tables with the ORM instead of generating its own schema, so the physical design from Part III, including partitions and constraints, is exactly what the application uses."));

// ---------------------------------------------------------------- 2 use cases
add(h1("2. Business use cases"));
add(p("The application supports an agent-assisted sale of accident and health and life products to individuals. The business goal is to price a quote in seconds using each applicant's health profile, approve low-risk applicants automatically, and spend underwriters' time only on the cases that need a person. Figure 1 is the Part III use case diagram; Part IV implements every use case on it except UC13 (worksite group enrollment), and adds UC14 for the data and model refresh."));
add(diag(`${P3}/use_cases/uc_diagram.png`, "Use case diagram (from Part III). All use cases except UC13 are implemented in Part IV.", 560));
add(table(["ID", "Use case", "Actor", "What the application does", "Main tables written"], [
  ["UC1", "Identify or register customer", "Agent", "Search by name, member id or number (keyset pages); register with address; reject a duplicate (same name + date of birth)", "edm.customer, customer_address"],
  ["UC2", "Select product, plan, riders", "Agent", "Choose one of 7 plans and its optional riders", "-"],
  ["UC3", "Complete health questionnaire", "Agent, applicant", "20 health and lifestyle answers, pre-filled from the latest assessment", "health.health_risk_profile"],
  ["UC4", "Request quote", "Agent", "Creates the quote with plan, riders, agent and 30-day expiry", "quote.quote, quote_rider"],
  ["UC5", "Get ML risk score", "ML scoring", "Predicted cost, chronic-risk probability, segment, tier and the top cost drivers", "ml.customer_risk_score"],
  ["UC6", "Calculate premium", "System", "Base (plan + riders) x (1 + loading for the tier); auto-approve or refer", "quote.quote"],
  ["UC7", "Review referred quote", "Underwriter", "Queue, notes with NLP risk flags; approve (optionally change loading) or decline with a reason", "quote.quote"],
  ["UC8", "Accept quote and sign", "Applicant", "Only a PRICED, unexpired quote can be accepted", "quote.quote"],
  ["UC9", "Issue policy", "System", "Contract, OWNER/PAYER/INSURED roles, one benefit per coverage, premiums, beneficiary", "edm.contract + 5 tables"],
  ["UC10", "Set up billing", "Billing", "Billing account and the first monthly invoice, due in 15 days", "edm.billingaccount, invoice, invoicedetail"],
  ["UC11", "Credit agent commission", "System", "Agent 20% and district coordinator 5% override, found through the recursive upline view", "edm.premiummgmtcontract"],
  ["UC12", "Expire stale quotes", "Scheduler", "Quotes past their expiry date become EXPIRED", "quote.quote"],
  ["UC14", "Refresh data and re-train", "Data steward, watcher", "New files are ingested, models re-trained and promoted, all members re-scored (section 4)", "ops.*, ml.*, health.*"],
], [600, 1600, 1150, 3960, 2050], "Implemented use cases"));
add(h2("2.1 Business rules"));
add(table(["Rule", "Value in the application"], [
  ["Risk tier", "VERY_HIGH if predicted cost >= 95th percentile of the training predictions; HIGH if >= 80th percentile or chronic-risk probability >= 0.50; MEDIUM if >= 40th percentile; otherwise LOW"],
  ["Premium loading by tier", "LOW -5%, MEDIUM 0%, HIGH +15%, VERY_HIGH +35% (the underwriter may set another loading)"],
  ["Automatic decision", "LOW and MEDIUM are priced and can be accepted at once; HIGH and VERY_HIGH are referred. The model never declines: only a person can."],
  ["Quote validity", "30 days; an expired quote cannot be accepted (UC12 marks it EXPIRED)"],
  ["Duplicates", "One customer per name + date of birth (alternate key); one open quote per customer and plan"],
  ["Premium mode", "Monthly modal premium = annual premium / 12; first invoice due 15 days after issue"],
  ["Commission", "Writing agent 20% of each benefit's annual premium; parent district coordinator 5% override"],
], [2300, 7060], "Business rules enforced by the services layer"));

// ---------------------------------------------------------------- 3 design
add(h1("3. Application design"));
add(h2("3.1 Architecture"));
add(p("The application has three tiers (Figure 2). The **presentation** tier is server-rendered HTML pages for agents, underwriters and the data steward. The **application** tier is a FastAPI service: thin route handlers in `app/main.py` call workflow services in `app/services.py`, which work on ORM objects defined in `app/models.py`. Pricing calls the **scoring adapter**, which belongs to the ML module and loads whatever model versions are currently active in the registry. The **data** tier is the Part III PostgreSQL database plus a file-based data lake owned by the ML module."));
add(diag(`${P4}/docs/diagrams/p4_application_architecture.png`, "Part IV application architecture"));
add(p("Two design decisions shape the rest of the system:"));
add(bullet("**The application and the ML module share one database but never call each other directly.** The pipeline writes members, notes, scores and registry rows; the application reads them. The only shared code is the feature mapping and the scoring adapter, so a quote is scored with exactly the same features the model was trained on."));
add(bullet("**Every user action is one transaction.** A service function receives a session, makes all its changes and the route commits once. If any step fails (for example a constraint), nothing is written. Issuing a policy writes rows into eight tables in one commit."));
add(h2("3.2 Workflow"));
add(p("Figure 3 is the Part III business process; Figure 4 shows the quote states the application enforces. A quote can only move along the arrows, and each move is one service function that first checks the current state."));
add(diag(`${P3}/use_cases/process_quote_to_policy.png`, "Quote-to-policy business process (from Part III)"));
add(diag(`${P4}/docs/diagrams/p4_quote_state_machine.png`, "Quote states and the use case behind each transition", 600));
add(h2("3.3 Database changes in Part IV"));
add(p("We kept the Part III physical design and only added what the application and the ML module needed. `db/build_database.sh` runs the scripts in the required order: Part III 01-03, Part IV 09, Part III 04-05, Part IV 10. Script 09 must run before the Part III materialized views because PostgreSQL does not allow altering a column that a view depends on."));
add(table(["Script", "Object", "Purpose"], [
  ["09", "health_risk_profile: StressLevel NUMERIC(3,1); Region; CoverageLevel", "Fields of the real insurance dataset that the cost model uses"],
  ["10", "ops.dataset_version", "One row per ingested file: fingerprint (SHA-256), bronze path, rows total / new / rejected"],
  ["10", "ml.pipeline_run", "One row per pipeline run: trigger, status, datasets changed, models trained and promoted"],
  ["10", "ml.model_registry (new columns)", "Run id, training time, secondary metric, dataset versions (JSONB), promotion decision, fairness (JSONB)"],
  ["10", "quote.quote (new columns)", "Chronic-risk probability, top factors (JSONB), underwriter note: the evidence behind every price"],
  ["10", "analytics.mv_underwriting_queue", "Denormalized queue: quote + customer + latest assessment + note flags in one row (section 6.4)"],
  ["10", "edm.contract_number_seq, invoice_number_seq", "Business numbers P100001..., INV500001..."],
  ["20", "Reference data", "2 products, 5 series, 7 plans, riders (incl. BASE coverage), territory, 3 associates and their manager contracts"],
], [800, 3700, 4860], "Schema additions in Part IV"));
add(h2("3.4 Pages and routes"));
add(table(["Route", "Page / action", "Use case"], [
  ["GET /", "Dashboard: counts, quote pipeline, risk tiers, champion models, recent quotes", "-"],
  ["GET /customers, /customers/new, /customers/{id}", "Search (keyset pages), register, customer 360 view", "UC1"],
  ["GET|POST /quotes/new", "Plan, riders and questionnaire; creates and prices the quote", "UC2-UC6"],
  ["GET /quotes/{id}/{date}; POST .../accept, .../issue", "Quote with price breakdown and explanation; accept; issue", "UC8-UC11"],
  ["GET /underwriting, /underwriting/{id}/{date}; POST", "Queue (materialized view), review with notes, decision", "UC7"],
  ["GET /policies/{lob}/{series}/{plan}/{number}", "Parties, benefits, invoice, commissions", "UC9-UC11"],
  ["GET /admin/pipeline; POST .../upload, .../run; POST /admin/expire", "Registry, runs, versions, lineage; land a file; run; expire quotes", "UC12, UC14"],
], [3700, 4460, 1200], "Application routes"));
add(p("Quotes are identified by (QuoteID, QuoteDate) because `quote.quote` is range-partitioned by month in Part III and the partition key must be part of the primary key. Putting the date in the URL lets every lookup prune to a single partition (section 6.4)."));

// ---------------------------------------------------------------- 4 ML
add(h1("4. ML module"));
add(p("The ML module (`ml_module/`) turns the Part III notebook into a service. It has one entry point, `pipeline.run()`, which three triggers call: the watcher (`python -m ml_module watch`), an upload on the ML pipeline page (run in the background), and the command line (`python -m ml_module run`)."));
add(h2("4.1 Models reused from Part III"));
add(table(["Model", "Task and data", "Algorithm chosen by CV", "Active version metrics", "Used for"], [
  ["A cost_model", "Annual medical cost, insurance dataset (real)", "Linear regression (vs random forest, gradient boosting)", "MAE $2,005, R2 0.885", "Price, tier, explanation"],
  ["B chronic_risk_model", "2+ chronic conditions, same data", "Logistic regression (vs gradient boosting)", "AUC 0.844, PR-AUC 0.483", "Tier (probability >= 0.5)"],
  ["C risk_segmentation", "Member segments", "K-means, k = 4", "Silhouette 0.194", "Segment shown to agents"],
  ["D anomaly", "Unusual cost patterns", "Isolation forest, re-fitted each batch", "-", "Flag on the customer page"],
  ["E note_specialty_classifier + rule NLP", "MTSamples clinical notes (unstructured)", "TF-IDF + logistic regression; negation-aware term rules", "Accuracy 0.879, macro-F1 0.863", "Note specialty, risk flags for underwriters"],
], [1700, 2000, 2100, 1700, 1860], "Models in the ML module"));
add(p("We changed one thing from Part III on purpose: training now uses a **stable hash split** (member id hashed into 1,000 buckets, 20% test). The same member always lands in the same split, so a model trained after new data arrives is never tested on rows it trained on, and a challenger and its champion can be compared on exactly the same test set."));
add(h2("4.2 The unstructured data pipeline"));
add(p("Clinical notes are free text and are handled differently from the member files at each stage:"));
add(numbered("**Landing to bronze.** The CSV is fingerprinted with SHA-256. A file seen before is skipped (`NO_CHANGE`); otherwise an immutable copy `bronze/clinical_notes/v002__file.csv` is kept and a dataset version is recorded."));
add(numbered("**Validation.** Rows without text or with too little text go to a quarantine file. Notes are de-duplicated by a hash of the normalized text."));
add(numbered("**Silver.** Each unique note is written once as `silver/clinical_notes/MTS-#####.txt`, with an index in parquet. A note that appears under several specialties keeps all of them, and its training label is the first specific one (not a generic heading such as 'Consult - History and Phy.')."));
add(numbered("**Information.** Each note becomes a row in `health.unstructured_medical_document` with its path in the lake, its specialty, a content hash and the **risk terms** found by the rule-based NLP (for example hypertension, diabetes, cardiac, CKD, family history). The rules ignore negated, uncertain, former and family mentions, so 'denies chest pain' does not raise a cardiac flag."));
add(numbered("**Knowledge.** The specialty classifier is re-trained when new notes arrive; the risk terms appear in the underwriting queue and on the review page next to the note text (Figure 13)."));
add(p("**Finding about the dataset.** While building this pipeline we found that MTSamples has only **2,357 unique texts among its 4,966 rows**: the same report is often filed under several specialties (for example under both 'Cardiovascular / Pulmonary' and 'Consult - History and Phy.'). In Part III we split the rows at random, so copies of a note could sit in both the training and the test set, and the 79% specialty accuracy reported there was probably too high. The Part IV pipeline removes duplicates before splitting. The new accuracy (0.88) is not directly comparable, because it is measured on fewer and more specific classes (specialties with at least 40 unique notes)."));
add(h2("4.3 Automatic re-training"));
add(diag(`${P4}/docs/diagrams/p4_ml_pipeline.png`, "One pipeline run, from a new file to re-scored members"));
add(p("A run (Figure 5) re-trains only the models whose input changed: new member files re-train models A, B and C; new notes re-train model E. Each new version is a **challenger**. It is evaluated on the current test set together with the active **champion**, and promoted only if it passes two checks:"));
add(bullet("**Quality, with a tolerance.** The challenger may be slightly worse than the champion, because a model trained on more recent data is usually preferable: cost MAE up to 2% higher, AUC up to 0.005 lower, silhouette up to 0.02 lower, specialty accuracy up to 0.01 lower."));
add(bullet("**Fairness.** For the chronic-risk model we compute the four-fifths ratio (lowest group's flag rate / highest group's) by gender and by region. A challenger whose ratio falls by more than 0.05 below the champion's is blocked even if it is more accurate."));
add(p("The decision and its reason are stored in `ml.model_registry`, together with the dataset versions used for training, so every model can be traced back to the exact files it learned from. Promotion deactivates the old version first; a partial unique index allows only one active version per model. After promotion, all members are re-scored and the materialized views are refreshed, and the application picks up the new versions on its next request."));
add(p("**The lake is transactional.** Our first version moved files into the lake before the database commit. When a run failed (section 5.3), the database rolled back but the files had already moved, so the next run treated them as processed. We redesigned the write path: new silver files are written as `.pending` and file moves are deferred; on commit they are renamed and moved, and on any error they are deleted together with the database rollback. A failed run can simply be re-run."));
add(h2("4.4 Evidence: three runs"));
add(table(["Run", "Trigger", "Input", "Result", "Seconds"], [
  ["1", "INITIAL", "members_2026_initial.csv (6,000 rows); mtsamples_initial.csv (4,000 rows, 2,266 unique notes, 32 quarantined)", "4 models v1 promoted; 6,000 members scored", "14.8"],
  ["2", "FILE_WATCH (upload)", "members_2026_q4_update.csv: 1,500 new members + 300 updated", "cost, chronic and segmentation v2 promoted; 7,502 scored", "13.4"],
  ["3", "FILE_WATCH (upload)", "mtsamples_new_notes.csv: 999 rows, 91 new unique notes, 1 quarantined", "specialty classifier v2 promoted", "4.9"],
  ["-", "same file again", "identical SHA-256", "NO_CHANGE, nothing re-trained", "<1"],
], [600, 1500, 3900, 2560, 800], "Pipeline runs in the demo (from ml.pipeline_run)"));
add(table(["Model", "Version", "Training rows", "Metric", "Promotion decision (stored)"], [
  ["cost_model", "v1 / v2", "4,828 / 6,035", "MAE $1,998 / $2,005", "v2: MAE 2,004.82 vs champion 2,002.64 on the new test set (tolerance +2%)"],
  ["chronic_risk_model", "v1 / v2", "4,828 / 6,035", "AUC 0.840 / 0.844", "v2: AUC 0.8444 vs 0.8432; four-fifths gender 0.934, region 0.756"],
  ["risk_segmentation", "v1 / v2", "6,000 / 7,500", "silhouette 0.194 / 0.194", "v2: 0.1940 vs 0.1938"],
  ["note_specialty_classifier", "v1 / v2", "1,171 / 1,224", "accuracy 0.882 / 0.879", "v2: 0.8788 vs champion 0.8457 on the new test set"],
], [2000, 900, 1400, 1800, 3260], "Model registry after run 3"));
add(p("The champion's score in the decision column differs from its original metric because it is re-measured on the current test set, which grows as data arrives. Comparing both models on the same rows is the point of the champion/challenger step."));
add(h2("4.5 Serving a quote"));
add(p("`score_applicant()` maps the customer and the new questionnaire to model features with the same function used for training, then returns the predicted cost, chronic-risk probability, segment, tier, loading and decision. For the linear cost model it also returns the **three answers that moved the prediction most** compared with an average member, in dollars; these are stored with the quote (`TopFactors`) and shown to agents and underwriters (Figures 9 and 13). The quote also stores the model versions used, so any price can be explained later even after the models change."));

// ---------------------------------------------------------------- 5 implementation
add(h1nb("5. Implementation and the ORM (extra credit)"));
add(table(["Layer", "Technology", "Why"], [
  ["Database", "PostgreSQL 16 (pg_trgm)", "The Part III physical design: partitions, indexes, materialized views, recursive views"],
  ["Driver", "psycopg 3", "Server-side prepared statements after 5 executions; pipelined executemany for bulk inserts"],
  ["Connectivity / ORM", "SQLAlchemy 2.0 (declarative, typed)", "Unit of work, identity map, relationship loading strategies, Core for set-based SQL"],
  ["Web", "FastAPI, Jinja2, uvicorn", "Small and fast; background tasks for pipeline runs started from the page"],
  ["ML", "pandas, scikit-learn, joblib, pyarrow", "Same stack as the Part III notebook"],
  ["Testing", "pytest + FastAPI TestClient; Playwright", "End-to-end tests and the screenshot tour"],
], [1800, 2700, 4860], "Technology stack"));
add(h2("5.1 How the ORM is used"));
add(p("The ORM maps the **existing** Part III tables; we never call `create_all()`. That required a few deliberate mappings:"));
add(bullet("**Real column names.** Part III columns are unquoted (stored lower-case, e.g. `custlastname`); each attribute names its column, so Python uses readable names (`last_name`)."));
add(bullet("**Composite keys and foreign keys.** Plans, riders, contracts and benefits have 3-5 column keys; quotes have (QuoteID, QuoteDate). These are mapped with `ForeignKeyConstraint` and composite primary keys."));
add(bullet("**Identity inside a composite key.** QuoteID is `GENERATED ALWAYS AS IDENTITY` inside a two-column key. SQLAlchemy does not assume an identity in a composite key, so the first test inserted riders with a NULL quote id. Declaring `Identity(always=True)` on the column made the ORM use `INSERT ... RETURNING`."));
add(code(`class Quote(Base):
    __tablename__ = "quote"
    __table_args__ = (
        ForeignKeyConstraint(["lineofbusiness", "seriesname", "planname"],
                             ["edm.productplan.lineofbusiness",
                              "edm.productplan.seriesname",
                              "edm.productplan.planname"]),
        {"schema": "quote"})
    quote_id: Mapped[int] = mapped_column(
        "quoteid", BigInteger, Identity(always=True), primary_key=True)
    quote_date: Mapped[date] = mapped_column(
        "quotedate", primary_key=True, default=date.today)
    riders: Mapped[list["QuoteRider"]] = relationship(
        cascade="all, delete-orphan", lazy="raise")`));
add(h2("5.2 ORM optimizations"));
add(table(["Technique", "Where", "Effect"], [
  ["lazy=\"raise\" on every relationship", "app/models.py", "Accidental lazy loading raises an error instead of silently issuing one query per row, so N+1 cannot slip into a page"],
  ["selectinload(...) per page", "customer 360, quote, policy, underwriting pages", "One extra query per relationship, regardless of the number of rows (6.4: 601 to 4 queries)"],
  ["load_only(...) and keyset pagination", "customer search", "Fetches six columns; next page uses customer_id > last id"],
  ["Bulk insert(...) with executemany / RETURNING", "pipeline member and assessment loads", "2,000 rows in one round trip instead of 2,000 flushes (4.9x faster)"],
  ["PostgreSQL upsert (on_conflict_do_update)", "batch scoring", "Re-scoring 7,500 members is idempotent; chunked to keep statements small"],
  ["expire_on_commit=False, one session per request", "app/db.py", "Objects stay usable after commit for rendering without reloading"],
  ["Core text() for set-based SQL", "sequences, REFRESH MATERIALIZED VIEW, DISTINCT ON reads", "Uses SQL where the ORM would add nothing"],
  ["Per-request SQL meter", "middleware + engine events", "Every page shows how many statements it ran and the time spent in the database (page footers in section 6)"],
], [2900, 2600, 3860], "ORM and connectivity optimizations"));
add(h2("5.3 Problems found while building, and fixes"));
add(table(["Problem", "Fix"], [
  ["Altering HRP columns failed: Part III materialized views depend on them", "Moved the change to script 09, run before the Part III views"],
  ["First pipeline run failed: specialty classifier had one class (MTSamples is sorted by specialty and de-duplication kept the first label)", "Aggregate all labels per unique note; label = first specific specialty; minimum 40 notes per class"],
  ["After that failure, the database rolled back but lake files had already moved", "Transactional lake staging (section 4.3)"],
  ["Riders inserted with NULL quote id", "Identity(always=True) on QuoteID (section 5.1)"],
  ["Contract insert failed: BillingMethod is VARCHAR(5)", "Use the Part I code DIRCT"],
  ["Real members' answers (e.g. stress 6.3) blocked the questionnaire form (step 0.5)", "step=\"any\" on decimal fields; the server validates ranges"],
], [4800, 4560], "Defects found by the tests and the screenshot tour"));

// ---------------------------------------------------------------- 6 evidence
add(h1("6. Evidence that it works"));
add(h2("6.1 Automated end-to-end tests"));
add(p("`tests/test_workflow.py` drives the application through its HTTP interface, exactly as the browser does, and checks the database afterwards. All six tests pass (`python -m pytest -v tests`, 2.0 seconds):"));
add(table(["Test", "What it proves"], [
  ["test_pages_render", "Every page renders"],
  ["test_duplicate_customer_is_rejected", "The alternate key rule (UC1)"],
  ["test_auto_approved_quote_to_policy", "Healthy applicant: PRICED, AUTO_APPROVE, explanation stored; accept; issue: 3 party roles, BASE + rider benefits, agent and coordinator commission; contract premium equals the quoted premium to the cent"],
  ["test_referred_quote_goes_through_underwriting", "Risky applicant is REFERRED and appears in the queue; cannot be accepted before review; approval with 50% loading re-prices to base x 1.5 and removes it from the queue; then accepted and issued"],
  ["test_decline_and_duplicate_open_quote", "A second open quote for the same plan is blocked; decline works"],
  ["test_customer_page_has_no_n_plus_one", "The customer 360 page of the customer with the most notes runs at most 8 SQL statements"],
], [3500, 5860], "End-to-end tests"));
add(h2("6.2 Screenshots: one complete run"));
add(p("The demo database was rebuilt from scratch (`scripts/reset_demo.sh`: DDL, reference data, initial data files, first pipeline run). The browser script `scripts/screenshot_tour.py` then used the application as an agent, an underwriter and a data steward. Every screenshot is from that single run, in order. The footer of each page shows how many SQL statements it ran."));
add(shot("01", "Dashboard after the initial pipeline run: 6,000 members scored by the v1 models"));
add(shot("03", "UC1: registering a new customer"));
add(shot("04", "UC2-UC3: plan, riders and health questionnaire"));
add(shot("05", "UC4-UC6: the quote priced by the models in real time, with the three answers that moved the predicted cost most. LOW tier, so it is approved automatically"));
add(shot("07", "UC8-UC11: after acceptance, the issued policy with its parties, benefits, first invoice and commissions, all created in one transaction"));
add(shot("08", "A high-risk applicant: VERY_HIGH tier, +35% loading, referred to an underwriter"));
add(shot("09", "UC7: the underwriting queue, read from the materialized view (one SQL statement)"));
add(shot("10", "UC7: reviewing an existing member's quote. The clinical note from the data lake is shown with the risk terms the NLP model found. See the note on demo data in section 8"));
add(shot("11", "UC7: the underwriter approves with a 50% loading and records the reason"));
add(shot("12", "The quote after the decision: re-priced, with the underwriter's reason stored"));
add(shot("14", "Customer 360 view: profile, ML score, assessments, quotes and clinical notes in seven SQL statements"));
add(h2("6.3 Screenshots: re-training after new data"));
add(shot("02", "ML pipeline page after the initial run: one run, four v1 champions, two dataset versions, lineage in the load log"));
add(shot("15", "UC14: landing a new member file from the application (the notes file was uploaded the same way)"));
add(shot("16", "After the two uploads: runs 2 and 3 re-trained only the affected models, promoted the v2 challengers with the stored reason and fairness ratios, and recorded the new dataset versions and lineage"));
add(shot("17", "Dashboard after re-training: 7,502 members re-scored by the v2 champions"));

add(h2("6.4 Query optimization and denormalization"));
add(p("`scripts/benchmarks.py` measures each optimization against the alternative it replaces on the demo database (7,502 customers). Each number is the median of 7-15 runs; write tests run in a transaction that is rolled back. For the underwriting queue we first created a realistic backlog of 1,872 referred quotes (one per HIGH or VERY_HIGH member) inside the transaction."));
add(table(["Area", "Before", "ms", "SQL", "After", "ms", "SQL", "Gain"], [
  ["Load 200 customers with assessments, scores, quotes", "lazy loading (N+1)", "242.4", "601", "selectinload", "15.9", "4", "15x"],
  ["Save 2,000 health assessments", "add + flush per row", "676.6", "2,000", "bulk insert", "139.0", "1", "4.9x"],
  ["Underwriting queue, 1,872 quotes", "live join + 2 subqueries", "17.8", "1", "materialized view", "5.0", "1", "3.6x"],
  ["Dashboard risk tiers", "DISTINCT ON over all scores", "2.5", "1", "snapshot MV", "1.1", "1", "2.2x"],
  ["Customer list, page at row 7,000", "OFFSET 7000", "1.0", "1", "keyset (id > last)", "0.4", "1", "2.6x"],
], [2150, 1700, 650, 650, 1500, 650, 650, 1410], "Measured optimizations"));
add(p("**Denormalization.** The underwriting queue is read on every visit by every underwriter, but it only changes when a quote is referred or decided. We therefore store it pre-joined in `analytics.mv_underwriting_queue` (quote, customer name and age, latest assessment, number of notes and their risk terms) and refresh it `CONCURRENTLY` from the services that change it, so readers are never blocked. The cost moves from every read to a refresh of about 0.1-0.3 s when the backlog is large. The Part III `mv_customer_risk_snapshot` plays the same role for the dashboard and is refreshed by the pipeline after re-scoring."));
add(p("**Two results we did not keep.** Loading 6 columns with `load_only()` instead of the whole customer row made no measurable difference, because the customer table is narrow. The trigram index on last names also made no measurable difference at 7,500 customers: a sequential scan finds 25 matches in under 1 ms. Both are cheap and will matter at the Part III volume of 50,000+ customers, but at the demo size the measurements do not show a gain, so we do not claim one."));
add(p("The plans below (EXPLAIN ANALYZE, from `docs/benchmarks.md`) show that the main lookups use the Part III physical design as intended:"));
add(code(`-- quote by key: partition pruning (18 of 19 monthly partitions skipped)
Append (actual rows=1)
  Subplans Removed: 18
  ->  Index Scan using quote_2026_12_pkey on quote_2026_12   Execution Time: 0.020 ms

-- next page of customers: index-only scan, no table access
Limit (actual rows=25)
  ->  Index Only Scan using customer_pkey on customer
        Index Cond: (customerid > 7000)   Heap Fetches: 0     Execution Time: 0.017 ms

-- latest assessment of one customer: covering index per yearly partition, merged in order
Limit (actual rows=1)
  ->  Merge Append   Sort Key: assessmentdate DESC
        ->  Index Scan using health_risk_profile_2026_customerid_... (rows=1)
Execution Time: 0.044 ms`));
add(p("The last plan also shows a limit of the design: without a date condition the assessment lookup cannot prune partitions and probes each yearly index. That costs 0.04 ms here; with many years of partitions, the application should pass a date range or keep the latest assessment id on the customer."));
add(h2("6.5 SQL statements per page"));
add(table(["Page", "Statements", "How"], [
  ["Customer search", "1", "load_only + keyset"],
  ["Underwriting queue", "1", "materialized view"],
  ["Quote detail", "4", "joined customer + selectinload riders"],
  ["ML pipeline page", "4", "four small ordered reads"],
  ["Underwriter review", "5", "quote, customer, notes, latest assessment"],
  ["Customer 360", "7", "one query per relationship (selectinload)"],
  ["Policy", "8", "contract, parties, benefits, premiums, invoices, commissions"],
  ["Dashboard", "10", "counts, KPIs, models, last run, recent quotes, tiers"],
], [2800, 1400, 5160], "Statements per page (from the page footers)"));

// ---------------------------------------------------------------- 7 RA
add(h1("7. Final reference architecture"));
add(p("Figure 21 is the final reference architecture. It keeps the four domains and the governance layer of Part III, and marks what now runs (bold) against what is designed or planned for the cloud (thin). The prototype runs every bold component on one machine; the infrastructure row gives the Azure service that replaces each part in production."));
add(diag(`${P4}/docs/diagrams/p4_final_reference_architecture.png`, "Final reference architecture"));
add(h2("7.1 Foundational principles"));
add(table(["Principle", "How the architecture applies it"], [
  ["One source of truth per fact", "Customers, contracts and quotes live only in the ODS; the lake keeps raw and cleaned files; derived data (scores, MVs) is always rebuilt from those"],
  ["Data drives decisions, people own them", "Models price and refer; only an underwriter declines or changes the loading, and must give a reason"],
  ["Everything is versioned and traceable", "Dataset versions, model versions, pipeline runs, load log; each quote stores the model versions and factors behind its price"],
  ["Change is automatic but gated", "New data re-trains models without manual steps, but a new model is used only if it passes the quality and fairness gates"],
  ["Fail safe", "Each user action and each pipeline run is all-or-nothing, including files in the lake"],
  ["Design for the target, prove on the prototype", "The same SQL, code and pipeline run locally and map one-to-one to managed cloud services"],
], [2700, 6660], "Foundational principles"));
add(h2("7.2 Organizing framework"));
add(p("The architecture is organized by **domain** and, inside the data, by **DIKW level**:"));
add(bullet("**Business domain:** the decisions the platform supports: sales, underwriting, policy administration and billing, distribution; care management and pricing reviews are the next uses of the same scores."));
add(bullet("**Application domain:** the Quote-to-Policy app, the underwriter workbench, the ML module and its registry, analytics, and the existing EDA systems from Parts I-II."));
add(bullet("**DIKW domain:** Data (landing and bronze files) becomes Information (validated silver data and the PostgreSQL ODS), then Knowledge (champion models), then Wisdom (loadings, referrals and recorded underwriting decisions). Outcomes flow back as the next training data."));
add(bullet("**Infrastructure domain:** database, lake storage, application runtime, scheduling, ML runtime and security."));
add(bullet("**Governance** applies across all of them (7.4)."));
add(h2("7.3 Methods"));
add(table(["Method", "Applied as"], [
  ["Medallion lakehouse (landing, bronze, silver)", "Immutable bronze copies; cleaned silver; the ODS as the curated layer"],
  ["ELT with validation and quarantine", "Load raw first, validate, quarantine bad rows with the reason, never drop data silently"],
  ["Change detection by fingerprint", "SHA-256 per file; only changed datasets trigger work"],
  ["MLOps: registry, champion/challenger, stable split", "Versioned artifacts, metrics and decisions; same test rows for both models"],
  ["Transactional unit of work", "ORM sessions for user actions; staged lake writes for pipeline runs"],
  ["Performance by design", "Partitioning, covering and trigram indexes, materialized views for read-heavy pages, eager loading, bulk writes, keyset paging"],
  ["Test-driven verification", "End-to-end tests and an automated browser tour on a freshly built database"],
], [3300, 6060], "Methods"));
add(h2("7.4 Governance"));
add(table(["Area", "Implemented in Part IV", "Production target"], [
  ["Data quality", "CHECK, FK and alternate-key constraints; schema and range checks; quarantine files with row counts; note de-duplication; load log per run", "Data quality rules in the catalog; alerts when the quarantine rate rises"],
  ["Loss prevention", "Transactional lake staging; rollback on any error; immutable bronze copies; reset script rebuilds everything from bronze", "Point-in-time restore and zone-redundant HA (Flexible Server); soft delete and versioning on ADLS"],
  ["Leak prevention", "No health data in URLs or logs (quote ids only); demo identities are synthetic; the app connects with one database role", "Entra ID groups mapped to least-privilege roles; row-level security by territory; Key Vault for secrets; private endpoints; masking of PHI in non-production copies"],
  ["Lifecycle", "Dataset and model versions kept; quotes expire after 30 days; partitions by month/year", "Detach and archive old partitions; lake lifecycle tiers (hot, cool, archive); retention per regulation"],
  ["Bias and fairness", "Four-fifths ratio by gender and region stored for every chronic-risk model; promotion blocked if it drops by more than 0.05", "Add age band and income; monitor ratios on live decisions, not only test data"],
  ["Accountability", "Every quote stores model versions, top factors, the decision and the underwriter's reason; every run and promotion is logged", "Audit logging (pgaudit) and a periodic model review"],
  ["Transparency", "Agents and underwriters see why a price is high; the registry page shows why each model was promoted", "Applicant-facing explanation of adverse decisions"],
], [1600, 4100, 3660], "Governance"));
add(p("**An open fairness issue.** The active chronic-risk model has a four-fifths ratio of 0.756 by region (0.934 by gender). It passed our gate, which blocks a model that is less fair than the current champion, but it is below the conventional 0.8 threshold. In production we would add an absolute floor (block below 0.8 unless a reviewer accepts it with a reason) and investigate whether the regional difference reflects real differences in chronic disease prevalence (CDC PLACES shows large regional variation) or a bias in the training data."));

// ---------------------------------------------------------------- 8 limits
add(h1("8. Limitations and disclosures"));
add(bullet("**Demo identities and note linkage.** The insurance cost dataset has no names, so the pipeline gives each member a deterministic synthetic name. MTSamples notes are not about these members; each note is linked to a random member for the demo. That is why a 34-year-old member's note can describe a 61-year-old patient (Figure 13). The pipeline and the screens work the same with real linked notes."));
add(bullet("**Real data, prototype scale.** All model training uses the real public datasets from Part III; the demo uses 7,500 of the members, split into an initial file and an update file to show re-training."));
add(bullet("**Local infrastructure.** The prototype runs on one machine: the watcher replaces cloud triggers and pg_cron (not installed locally, so the Part III job script 06 is not run; UC12 runs from the dashboard button instead). The cloud mapping is in section 7."));
add(bullet("**Security is designed, not built.** The prototype has no login; roles and row-level security are part of the target architecture."));
add(bullet("**Specialty accuracy.** Part III's 79% was likely inflated by duplicate notes (section 4.2); the Part IV figure is measured without duplicates on a smaller set of classes."));

// ---------------------------------------------------------------- 9 repo
add(h1("9. Repository and how to run"));
add(new Paragraph({ spacing: { after: 160 }, children: [new TextRun({ text: "GitHub: ", bold: true }),
  new ExternalHyperlink({ link: GITHUB, children: [new TextRun({ text: GITHUB, style: "Hyperlink" })] })] }));
add(table(["Folder", "Contents"], [
  ["part1_er_model/", "Part I report and ER diagrams"],
  ["part2_hybrid_logical_model/", "Part II report and diagrams"],
  ["part3_physical_design_ml/", "Part III DDL (01-06), tests, use cases, ML notebook and models, big data platform"],
  ["part4_application/app/", "FastAPI routes, services, ORM models, templates"],
  ["part4_application/ml_module/", "Lake, features, NLP, training, registry, scoring, pipeline and watcher"],
  ["part4_application/db/", "Part IV SQL (09, 10, 20) and build_database.sh"],
  ["part4_application/scripts/", "reset_demo.sh, make_demo_batches.py, screenshot_tour.py, benchmarks.py"],
  ["part4_application/tests/, docs/", "End-to-end tests; screenshots, diagrams, benchmark and test output"],
  ["data/", "The public datasets used for training"],
], [3300, 6060], "Repository layout"));
add(code(`pip install -r requirements.txt
export PGHOST=localhost PGPORT=5432 PGUSER=postgres
export DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/insurance_app
cd part4_application
bash scripts/reset_demo.sh            # build DB, land files, first run
uvicorn app.main:app --port 8000      # http://localhost:8000
python -m ml_module watch             # second terminal: re-train when files land
python -m pytest -v tests             # end-to-end tests
python scripts/benchmarks.py          # optimization measurements`));

// ---------------------------------------------------------------- document
const doc = new Document({
  creator: "Sharanya Chaudhuri, Denise Thuong",
  title: "Part IV - Insurance Quote-to-Policy",
  styles: {
    default: { document: { run: { font: FONT, size: 21 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 32, bold: true, color: "1F3864" }, paragraph: { spacing: { before: 240, after: 160 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 26, bold: true, color: "2F5597" }, paragraph: { spacing: { before: 240, after: 120 }, keepNext: true, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 22, bold: true }, paragraph: { spacing: { before: 180, after: 80 }, keepNext: true, outlineLevel: 2 } },
    ],
  },
  numbering: { config: [
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "\u2022", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 540, hanging: 270 } } } },
      { level: 1, format: LevelFormat.BULLET, text: "\u2013", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 1080, hanging: 270 } } } }] },
    { reference: "numbers", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 540, hanging: 300 } } } }] },
  ] },
  sections: [{
    properties: { page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } },
    footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER,
      children: [new TextRun({ text: "Chaudhuri & Thuong - Part IV - page ", size: 16, color: "666666" }),
        new TextRun({ children: [PageNumber.CURRENT], size: 16, color: "666666" })] })] }) },
    children: body,
  }],
});
const out = process.argv[2] || "chaudhuri_thuong_final-project_fa26.docx";
Packer.toBuffer(doc).then((b) => { fs.writeFileSync(out, b); console.log("wrote", out, fig, "figures", tab, "tables"); });
