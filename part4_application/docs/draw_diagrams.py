"""Part IV diagrams (same drawing style as the Part III reference architecture).
python docs/draw_diagrams.py  -> docs/diagrams/*.png
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

OUT = Path(__file__).resolve().parent / "diagrams"
OUT.mkdir(exist_ok=True)
INK = "#333333"
plt.rcParams["font.family"] = "DejaVu Sans"


class Canvas:
    def __init__(self, w, h, title, subtitle=""):
        self.fig, self.ax = plt.subplots(figsize=(w, h))
        self.ax.set_xlim(0, w); self.ax.set_ylim(0, h); self.ax.axis("off")
        self.w, self.h = w, h
        self.ax.text(w / 2, h - 0.35, title, ha="center", fontsize=16, weight="bold")
        if subtitle:
            self.ax.text(w / 2, h - 0.72, subtitle, ha="center", fontsize=10, color="#555555")

    def band(self, x, y, w, h, title, fc, ec, right=False, bottom=False):
        self.ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc=fc, ec=ec, lw=1.5))
        self.ax.text(x + w - 0.22 if right else x + 0.22, y + 0.14 if bottom else y + h - 0.16, title, fontsize=11,
                     weight="bold", color=ec, va="bottom" if bottom else "top", ha="right" if right else "left", zorder=6)

    def text(self, x, y, t, ha="center", color=INK, fs=8.3, **kw):
        self.ax.text(x, y, t, ha=ha, va="center", fontsize=fs, color=color, zorder=5,
                     bbox=dict(fc="white", ec="none", pad=0.6), **kw)

    def box(self, x, y, w, h, title, body="", ec="#2F5597", bold=False, fc="white", fs=9.2, bfs=8.0):
        self.ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08", fc=fc, ec=ec,
                                         lw=2.4 if bold else 1.1, zorder=3))
        if not body:
            self.ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=fs, weight="bold", zorder=4)
            return
        self.ax.text(x + w / 2, y + h - 0.12, title, ha="center", va="top", fontsize=fs, weight="bold", zorder=4)
        if body:
            nt = title.count("\n") + 1
            self.ax.text(x + w / 2, y + h - 0.14 - 0.24 * nt - 0.06, body, ha="center", va="top", fontsize=bfs,
                         zorder=4, linespacing=1.3)

    def arrow(self, p, q, color=INK, ls="-", rad=0.0, lw=1.4, label="", lx=0, ly=0.12, style="-|>", fs=8):
        self.ax.add_patch(FancyArrowPatch(p, q, arrowstyle=style, mutation_scale=14, color=color, lw=lw, ls=ls,
                                          connectionstyle=f"arc3,rad={rad}", zorder=2))
        if label:
            self.ax.text((p[0] + q[0]) / 2 + lx, (p[1] + q[1]) / 2 + ly, label, ha="center", fontsize=fs, color=color,
                         zorder=5, bbox=dict(fc="white", ec="none", pad=0.5))

    def save(self, name):
        self.fig.savefig(OUT / name, dpi=160, bbox_inches="tight", facecolor="white")
        plt.close(self.fig)
        print("saved", name)


# ------------------------------------------------------------------ 1. application architecture
c = Canvas(16, 10.2, "Part IV Application Architecture - Quote-to-Policy with an ML module",
           "Three-tier web app on the Part III PostgreSQL design; the ML module shares the database and owns the data lake")
A, M, D, G = "#2F5597", "#C55A11", "#2E7D32", "#7030A0"
c.band(0.2, 7.95, 15.6, 1.3, "PRESENTATION (browser, HTML pages)", "#F6F0FB", G)
for i, (t, b) in enumerate([("Agent / customer pages", "register, questionnaire, quote, accept, policy"),
                            ("Underwriter workbench", "queue, notes with NLP flags, approve / decline"),
                            ("ML pipeline admin", "upload files, runs, registry, lineage")]):
    c.box(0.5 + i * 5.1, 8.07, 4.7, 0.72, t, b, ec=G, fs=9, bfs=7.8)

c.band(0.2, 3.55, 9.6, 4.2, "APPLICATION (FastAPI, Python)", "#EEF3FA", A)
c.box(0.5, 6.15, 4.3, 1.05, "Routes  app/main.py", "HTTP + Jinja2 templates; SQL-count\nmiddleware (statements and ms per page)", ec=A, bold=True)
c.box(5.2, 6.15, 4.3, 1.05, "Workflow services  app/services.py", "UC1-UC12 as transactions; state\nchecks; one unit of work per action", ec=A, bold=True)
c.box(0.5, 3.8, 4.3, 1.95, "SQLAlchemy 2.0 ORM  app/models.py",
      "24 mapped classes on the existing schema\n(no create_all); composite keys;\nlazy='raise' + selectinload; bulk insert,\nRETURNING, upsert; keyset pages", ec=A, bold=True)
c.box(5.2, 3.8, 4.3, 1.95, "Scoring adapter  ml_module/scoring.py",
      "loads the champion models; same feature\nmapping as training; tier, loading,\ndecision, top factors; reloads when\na new version is promoted", ec=M, bold=True)
c.arrow((4.8, 6.67), (5.2, 6.67)); c.arrow((2.65, 6.15), (2.65, 5.77)); c.arrow((7.35, 6.15), (7.35, 5.77))
c.arrow((5.5, 6.15), (4.82, 5.5))

c.band(10.0, 3.55, 5.8, 4.2, "ML MODULE  ml_module/", "#FFF6EE", M)
c.box(10.25, 6.15, 5.3, 1.05, "Watcher / CLI / background task", "python -m ml_module watch | run | status;\nadmin upload starts a run in the background", ec=M, bold=True)
c.box(10.25, 3.8, 2.55, 1.95, "Pipeline", "ingest + validate, ODS upsert,\nre-train changed models,\nchampion/challenger,\nre-score, refresh MVs", ec=M, bold=True, bfs=7.4)
c.box(13.0, 3.8, 2.55, 1.95, "Models", "A cost  B chronic risk\nC segments  D anomalies\nE note specialty\n+ rule-based NLP terms", ec=M, bold=True, bfs=7.6)
c.arrow((11.5, 6.15), (11.5, 5.77)); c.arrow((12.8, 4.8), (13.0, 4.8))

c.band(0.2, 1.1, 9.6, 2.2, "DATA - PostgreSQL 16 (Part III physical design)", "#EEF7EE", D, bottom=True)
schemas = [("edm", "customer, contract,\nbilling, commissions"), ("health", "risk profiles,\nclinical notes"),
           ("quote", "quotes (monthly\npartitions), riders"), ("ml / ops", "registry, scores,\nruns, versions"),
           ("analytics", "materialized views,\nupline view")]
for i, (t, b) in enumerate(schemas):
    c.box(0.45 + i * 1.88, 1.55, 1.75, 1.45, t, b, ec=D, bfs=7.5)
c.band(10.0, 1.1, 5.8, 2.2, "DATA LAKE (files)", "#EEF7EE", D, bottom=True)
for i, (t, b) in enumerate([("landing", "new CSV\nfiles"), ("bronze", "immutable\ncopies"),
                            ("silver", "parquet,\nnote .txt"), ("models", "vN.joblib\nartifacts")]):
    c.box(10.2 + i * 1.4, 1.55, 1.3, 1.45, t, b, ec=D, bfs=7.5)
c.arrow((2.65, 3.8), (2.65, 3.02), lw=1.8)
c.arrow((7.35, 3.8), (7.35, 3.02), lw=1.8)
c.arrow((10.6, 3.8), (8.6, 3.02), lw=1.8, color=M)
c.text(9.85, 3.43, "upserts, scores, runs", color=M, fs=7.8)
c.arrow((11.5, 3.8), (11.5, 3.02), lw=1.8, color=M)
c.arrow((14.2, 3.8), (14.2, 3.02), lw=1.8, color=M)
c.save("p4_application_architecture.png")

# ------------------------------------------------------------------ 2. quote lifecycle
c = Canvas(14.2, 6.6, "Quote lifecycle - states and the use case behind each transition",
           "Every transition is one database transaction in app/services.py; QuoteStatus is enforced by a CHECK constraint")
st = {"PRICED": (5.0, 3.9), "REFERRED": (5.0, 1.1), "ACCEPTED": (8.8, 3.9), "BOUND": (12.6, 3.9),
      "DECLINED": (8.8, 1.1), "EXPIRED": (8.8, 5.3)}
colors = {"PRICED": "#18794E", "REFERRED": "#A15C00", "ACCEPTED": "#1F5FBF", "BOUND": "#18794E",
          "DECLINED": "#B42318", "EXPIRED": "#616E7C"}
c.box(0.2, 1.95, 2.5, 1.1, "New request", "UC2-UC4: plan, riders,\nquestionnaire; UC5/UC6 score", ec=INK, bfs=7.8)
for k, (x, y) in st.items():
    c.box(x - 1.1, y - 0.4, 2.2, 0.8, k, ec=colors[k], bold=True, fs=10.5)
c.arrow((2.7, 2.85), (3.9, 3.75)); c.text(2.95, 3.55, "tier LOW / MEDIUM", ha="right")
c.arrow((2.7, 2.15), (3.9, 1.25)); c.text(2.95, 1.45, "tier HIGH / VERY_HIGH", ha="right")
c.arrow((5.0, 1.5), (5.0, 3.5)); c.text(5.15, 2.5, "UC7 underwriter approves\n(may change loading)", ha="left")
c.arrow((6.1, 1.1), (7.7, 1.1)); c.text(6.9, 1.32, "UC7 decline")
c.arrow((6.1, 3.9), (7.7, 3.9)); c.text(6.9, 4.12, "UC8 accept + sign")
c.arrow((9.9, 3.9), (11.5, 3.9)); c.text(10.7, 4.12, "UC9 issue policy")
c.arrow((5.6, 4.3), (7.7, 5.3), ls="--"); c.text(6.3, 5.05, "UC12 past expiry date", ha="right")
c.ax.text(12.6, 3.25, "creates in one transaction:\nContract + 3 party roles\nbenefits + premiums\nbilling account + first invoice\nagent + coordinator commission",
          ha="center", va="top", fontsize=8.3, color="#18794E", linespacing=1.35)
c.save("p4_quote_state_machine.png")

# ------------------------------------------------------------------ 3. ML pipeline
c = Canvas(16, 7.6, "ML module - automatic ingestion, re-training and promotion",
           "One run per new file set; database work and lake file moves are committed or rolled back together")
steps = [("1 Detect", "watcher polls landing/;\nupload starts a run; SHA-256\nfingerprint (same file = no change)"),
         ("2 Bronze", "immutable copy v###__file.csv;\nops.dataset_version row"),
         ("3 Validate", "schema + range checks; bad rows\nto quarantine; notes de-duplicated\nby content hash"),
         ("4 Silver", "merge by member id / note hash;\nparquet + one .txt per note\n(written as .pending)"),
         ("5 ODS upsert", "bulk insert customers and risk\nprofiles; notes with NLP risk\nterms; ops.load_log")]
for i, (t, b) in enumerate(steps):
    c.box(0.3 + i * 3.15, 4.85, 2.85, 1.5, t, b, ec=M, bold=True, bfs=7.7)
    if i < 4:
        c.arrow((0.3 + i * 3.15 + 2.86, 5.6), (0.3 + (i + 1) * 3.15, 5.6), color=M, lw=1.8)
steps2 = [("6 Re-train", "only models whose dataset\nchanged; stable hash split;\nCV model selection"),
          ("7 Compare", "challenger vs champion on the\nsame new test set; tolerance\nper metric"),
          ("8 Fairness gate", "four-fifths ratio by gender and\nregion may not drop by more\nthan 0.05 vs champion"),
          ("9 Register", "artifact vN.joblib; registry row\nwith metrics, data versions\nand the decision"),
          ("10 Score + refresh", "batch re-score all members;\nanomalies; REFRESH MVs\nCONCURRENTLY")]
for i, (t, b) in enumerate(steps2):
    x = 0.3 + (4 - i) * 3.15
    c.box(x, 2.45, 2.85, 1.5, t, b, ec=M, bold=True, bfs=7.7)
    if i < 4:
        c.arrow((x, 3.2), (x - 0.29, 3.2), color=M, lw=1.8)
c.arrow((14.3, 4.85), (14.3, 3.96), color=M, lw=1.8)
c.box(0.3, 0.9, 7.5, 0.9, "Commit", "pipeline_run = OK;  .pending -> .parquet;  landing -> processed/", ec="#18794E", bold=True, bfs=8.2)
c.box(8.3, 0.9, 7.4, 0.9, "Any error -> rollback", "database rolled back;  pending + created files deleted;  run = FAILED", ec="#B42318", bold=True, bfs=8.2)
c.arrow((1.7, 2.45), (1.7, 1.81), color="#18794E", lw=1.8)
c.save("p4_ml_pipeline.png")

# ------------------------------------------------------------------ 4. final reference architecture
c = Canvas(20, 11.25, "Final Reference Architecture - ML-driven Insurance Database Application",
           "Four domains under one governance layer. Bold outline = built and running in Part IV; thin = designed (Parts I-III) or cloud target")
B, A, D, I, R = "#7030A0", "#2F5597", "#C55A11", "#2E7D32", "#C00000"
c.band(0.2, 8.25, 15.9, 2.0, "1  BUSINESS DOMAIN - decisions supported", "#F6F0FB", B, right=True)
biz = [("Quote-to-policy sales", "risk-priced quote in seconds;\nauto-approve or refer", True),
       ("Underwriting", "human decision on HIGH /\nVERY_HIGH with notes + reason", True),
       ("Policy admin + billing", "contract, roles, benefits,\nfirst invoice in one step", True),
       ("Distribution", "agent + coordinator\ncommission via upline", True),
       ("Care management", "outreach to members with\nhigh chronic-risk scores", False),
       ("Product + pricing", "segment plans; rate revision\nfrom predicted vs actual", False)]
for i, (t, b, n) in enumerate(biz):
    c.box(0.4 + i * 2.6, 8.4, 2.45, 1.08, t, b, ec=B, bold=n, bfs=7.9)
c.band(0.2, 6.0, 15.9, 2.0, "2  APPLICATION DOMAIN", "#EEF3FA", A, right=True)
apps = [("Quote-to-Policy app", "FastAPI + SQLAlchemy ORM;\nUC1-UC12 workflow", True),
        ("Underwriter workbench", "MV queue, NLP note flags,\nmodel top factors", True),
        ("ML module", "watcher, pipeline,\nchampion/challenger", True),
        ("Model registry + runs", "versions, metrics, fairness,\npromotion decisions", True),
        ("Analytics / BI", "materialized views;\nPower BI (cloud target)", False),
        ("Existing EDA systems", "Enterprise TDS / ODS\n(Parts I-II)", False)]
for i, (t, b, n) in enumerate(apps):
    c.box(0.4 + i * 2.6, 6.15, 2.45, 1.08, t, b, ec=A, bold=n, bfs=7.9)
c.band(0.2, 3.0, 15.9, 2.75, "3  DIKW DOMAIN - from raw data to decisions", "#FFF6EE", D, right=True)
dikw = [("DATA", "lake landing + bronze", "member files, clinical notes\n(MTSamples), CDC PLACES, BRFSS;\nfingerprinted versions"),
        ("INFORMATION", "silver + PostgreSQL ODS", "validated, de-duplicated;\npartitioned tables; MVs;\nNLP risk terms per note"),
        ("KNOWLEDGE", "champion models", "cost, chronic risk, segments,\nanomalies, note specialty;\nre-trained when data changes"),
        ("WISDOM", "actions", "premium loading -5% to +35%;\nreferral; underwriter decision\nand reason stored with quote")]
for i, (lvl, t, b) in enumerate(dikw):
    x = 0.45 + i * 3.95
    c.box(x, 3.7, 3.45, 1.5, f"{lvl}\n{t}", b, ec=D, bold=True, bfs=8)
    if i < 3:
        c.arrow((x + 3.47, 4.45), (x + 3.93, 4.45), color=D, lw=2)
c.arrow((14.2, 3.68), (2.2, 3.68), color=D, ls=(0, (4, 3)), lw=1.3, rad=-0.05)
c.text(11.0, 3.2, "feedback loop: new member files, quote outcomes and decisions become the next training data",
       color=D, fs=8.3, style="italic")
c.band(0.2, 0.25, 15.9, 2.5, "4  INFRASTRUCTURE DOMAIN - prototype (bold) and Azure target", "#EEF7EE", I, right=True)
infra = [("PostgreSQL 16", "partitions, indexes, MVs;\ntarget: Flexible Server,\nzone-redundant HA, PITR", True),
         ("File data lake", "landing / bronze / silver /\nmodels; target: ADLS Gen2\n+ lifecycle tiers", True),
         ("App runtime", "uvicorn (ASGI);\ntarget: Container Apps\nbehind Front Door", True),
         ("Scheduling", "watcher + background runs;\ntarget: ADF triggers,\npg_cron jobs", True),
         ("ML runtime", "scikit-learn, joblib;\ntarget: Databricks +\nMLflow registry", False),
         ("Security", "target: Entra ID roles,\nKey Vault secrets,\nprivate endpoints", False)]
for i, (t, b, n) in enumerate(infra):
    c.box(0.4 + i * 2.6, 0.45, 2.45, 1.38, t, b, ec=I, bold=n, bfs=7.9)
for x in (1.6, 4.2, 6.8):
    c.arrow((x, 8.38), (x, 7.25), color="#888888", style="<|-|>")
c.arrow((6.8, 6.13), (6.8, 5.22), color="#888888", style="<|-|>")
c.arrow((1.6, 1.85), (1.6, 3.68), color="#888888", style="<|-|>")
c.arrow((6.8, 1.85), (6.8, 3.68), color="#888888", style="<|-|>")

c.band(16.4, 0.25, 3.4, 10.0, "GOVERNANCE", "#FDF2F2", R)
gov = [("Data quality", "schema + range checks;\nquarantine files; dedupe;\nCHECK / FK constraints;\nload log per run"),
       ("Loss + leak prevention", "transactional lake staging;\nrollback on error; PITR;\nleast-privilege roles;\nno PHI in logs or URLs"),
       ("Lifecycle", "versioned datasets + models;\npartition detach / archive;\nquote expiry; retention"),
       ("Bias + fairness", "four-fifths ratio by gender\nand region; promotion blocked\nif it drops by > 0.05"),
       ("Accountability +\ntransparency", "model version + top factors\non every quote; human\ndecision + reason; run log")]
for i, (t, b) in enumerate(gov):
    c.box(16.6, 8.0 - i * 1.92, 3.0, 1.65, t, b, ec=R, bold=True, bfs=7.8)
c.save("p4_final_reference_architecture.png")
