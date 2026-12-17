"""
Clinical-note text analytics (Model E from Part III).

* extract_terms(): rule-based risk-term extraction with negation, list negation,
  uncertainty, former-smoker and relative (family history) rules. The rules were
  refined in Part III after hand audits (97% precision for diabetes, 83% smoking).
* specialty classifier: TF-IDF + logistic regression routes a note to its specialty.
"""
from __future__ import annotations

import re

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

TERMS = {"diabetes": r"\bdiabet\w*|\ba1c\b|metformin|insulin", "hypertension": r"hypertension|high blood pressure|\bhtn\b",
         "obesity": r"\bobes\w*|morbid(ly)? obese",
         "smoking": r"\bsmok(es|ed|er|ers|ing)\b|tobacco|cigarettes?|pack[- ]?y(ea)?r",
         "cardiac": r"myocardial infarction|coronary artery disease|\bcad\b|stent",
         "copd_asthma": r"\bcopd\b|emphysema|asthma", "ckd": r"chronic kidney disease|renal insufficiency|renal failure",
         "cancer": r"carcinoma|cancer|malignan\w*", "family_history": r"family history"}
NEG = re.compile(r"\b(no|not|never|nor|denies|denied|without|no known|doesn't|does not)\b[^.;:]{0,60}$")
LIST_NEG = re.compile(r"\b(negative for|denies|denied|no history of|not complicated by|free of|absence of)\b")
UNCERTAIN = re.compile(r"\b(possible|possibly|rule out|r/o|questionable|suspected|concern(ed)? (for|with|about)|screen(ing)? for)\b[^.;:]{0,40}$")
FORMER = re.compile(r"\b(quit|quitting|used to|former|formerly|ex-?smoker|stopped|previously|in the past|up until|ago)\b")
TRYING = re.compile(r"\b(try|tries|tried|trying|wants?|unable|help\w*|failed)\b[^.;:]{0,30}\bquit")
POSTNEG = re.compile(r"^\W{0,3}(none|no|denied|negative|never)\b")
RELATIVE = re.compile(r"\b(mother|mom|father|dad|parents?|sisters?|brothers?|siblings?|grand(mother|father|parents?)|aunts?|uncles?|"
                      r"sons?|daughters?|husband|wife|relatives?|cousins?|family|household|home)\b")
NOT_SPECIALTY = {"Consult - History and Phy.", "SOAP / Chart / Progress Notes", "Discharge Summary", "Letters",
                 "Office Notes", "Emergency Room Reports", "Surgery", "Radiology", "General Medicine"}


def sentences(text: str) -> list[str]:
    return [s.lower() for s in re.split(r"(?<=[.!?;])\s*,?\s*|,\s*(?=[A-Z][A-Z /&-]+:)|\n", str(text)) if s.strip()]


def extract_terms(text: str) -> list[str]:
    found = set()
    for sent in sentences(text):
        if "family history" in sent or RELATIVE.search(sent):
            if any(re.search(TERMS[t], sent) for t in TERMS if t != "family_history") and \
                    not re.search(r"non[- ]?contributory|negative|unremarkable", sent):
                found.add("family_history")
            continue
        for t, pat in TERMS.items():
            if t == "family_history":
                continue
            for mt in re.finditer(pat, sent):
                window = sent[max(0, mt.start() - 50):mt.start()]
                if NEG.search(window) or re.search(r"\bnon[- ]?\S*\s?$", window):
                    continue
                if LIST_NEG.search(sent[:mt.start()]) or UNCERTAIN.search(window):
                    continue
                if POSTNEG.search(sent[mt.end():mt.end() + 12]):
                    continue
                if t == "smoking" and FORMER.search(sent) and not TRYING.search(sent):
                    continue
                found.add(t)
                break
    return sorted(found)


def specialty_training_set(notes: pd.DataFrame, min_notes: int = 40) -> pd.DataFrame:
    """Specialties with enough UNIQUE notes; generic document types are not specialties."""
    counts = notes["medical_specialty"].value_counts()
    keep = [s for s in counts.index if counts[s] >= min_notes and s not in NOT_SPECIALTY]
    return notes[notes["medical_specialty"].isin(keep)]


def make_specialty_classifier():
    return make_pipeline(TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=3, max_features=40000,
                                         sublinear_tf=True),
                         LogisticRegression(max_iter=3000, C=4, class_weight="balanced"))
