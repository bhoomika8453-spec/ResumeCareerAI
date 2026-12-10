import csv
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.svm import LinearSVC

from backend.services.resume_matcher import preprocess_nlp_text


TARGET_CATEGORIES = [
    "Python Developer",
    "Web Developer",
    "Data Scientist",
    "Machine Learning Engineer",
    "Java Developer",
]

# Optional canonical mapping for common public dataset label variants
CATEGORY_ALIASES = {
    "python developer": "Python Developer",
    "web developer": "Web Developer",
    "web designing": "Web Developer",
    "data scientist": "Data Scientist",
    "data science": "Data Scientist",
    "machine learning engineer": "Machine Learning Engineer",
    "ml engineer": "Machine Learning Engineer",
    "java developer": "Java Developer",
}

MODEL_PIPELINE_VERSION = "1.0"
DEFAULT_MODELS_DIR = os.path.abspath("ml_models")
MODEL_FILENAME = "svm_resume_classifier.joblib"
VECTORIZER_FILENAME = "svm_tfidf_vectorizer.joblib"
METADATA_FILENAME = "svm_model_metadata.json"

MIN_SAMPLES_PER_CLASS = 5
MIN_CLASSES_REQUIRED = 2

_MODEL_CACHE = {}


def _clean_resume_for_classification(text):
    """Strip URLs/emails/noise and normalize resume text for SVM TF-IDF features."""
    if not text:
        return ""
    cleaned = re.sub(r"http\S+|www\.\S+", " ", text)
    cleaned = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", " ", cleaned)
    return preprocess_nlp_text(cleaned)


def _artifact_paths(models_dir=DEFAULT_MODELS_DIR):
    return (
        os.path.join(models_dir, MODEL_FILENAME),
        os.path.join(models_dir, VECTORIZER_FILENAME),
        os.path.join(models_dir, METADATA_FILENAME),
    )


def _normalize_category_label(raw_label, normalize_aliases=True):
    """Match a dataset label against the 5 target categories."""
    if not raw_label:
        return None
    stripped = raw_label.strip()
    if stripped in TARGET_CATEGORIES:
        return stripped
    if normalize_aliases:
        return CATEGORY_ALIASES.get(stripped.lower())
    return None


def load_labelled_dataset(csv_path, normalize_aliases=True):
    """Load and validate a labelled CSV resume dataset without fabricating samples."""
    if not csv_path or not os.path.isfile(csv_path):
        raise ValueError("Dataset file was not found.")

    rows = None
    last_error = None
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with open(csv_path, "r", encoding=encoding, newline="") as handle:
                reader = csv.DictReader(handle)
                if not reader.fieldnames:
                    raise ValueError("CSV file has no header row.")
                rows = list(reader)
                fieldnames = [f.strip() for f in reader.fieldnames]
                break
        except UnicodeDecodeError as exc:
            last_error = exc

    if rows is None:
        raise ValueError(f"Unable to decode CSV file: {last_error}")

    lower_map = {name.lower(): name for name in fieldnames}
    text_col = lower_map.get("resume") or lower_map.get("resume_text") or lower_map.get("text")
    label_col = lower_map.get("category") or lower_map.get("job_category") or lower_map.get("label")

    if not text_col or not label_col:
        raise ValueError(
            "CSV must contain 'Category' (or 'category'/'label') and 'Resume' (or 'resume_text'/'text') columns."
        )

    texts = []
    labels = []
    skipped_unmapped = 0
    skipped_empty = 0

    for row in rows:
        raw_text = (row.get(text_col) or "").strip()
        raw_label = (row.get(label_col) or "").strip()

        if not raw_text:
            skipped_empty += 1
            continue

        canonical_label = _normalize_category_label(raw_label, normalize_aliases=normalize_aliases)
        if canonical_label is None:
            skipped_unmapped += 1
            continue

        cleaned_text = _clean_resume_for_classification(raw_text)
        if not cleaned_text:
            skipped_empty += 1
            continue

        texts.append(cleaned_text)
        labels.append(canonical_label)

    category_counts = dict(Counter(labels))
    return {
        "texts": texts,
        "labels": labels,
        "category_counts": category_counts,
        "total_rows": len(rows),
        "usable_rows": len(texts),
        "skipped_unmapped": skipped_unmapped,
        "skipped_empty": skipped_empty,
    }


def validate_training_data(texts, labels, test_size=0.2):
    """Verify sufficient samples, class coverage, and stratified split feasibility."""
    if not texts or not labels or len(texts) != len(labels):
        raise ValueError("Insufficient training data: no valid labelled resumes found.")

    counts = Counter(labels)
    present_classes = sorted(counts.keys())

    if len(present_classes) < MIN_CLASSES_REQUIRED:
        raise ValueError(
            f"Insufficient training data: at least {MIN_CLASSES_REQUIRED} target categories are required, found {len(present_classes)}."
        )

    under_min = {cat: cnt for cat, cnt in counts.items() if cnt < MIN_SAMPLES_PER_CLASS}
    if under_min:
        details = ", ".join(f"{cat}: {cnt}" for cat, cnt in sorted(under_min.items()))
        raise ValueError(
            f"Insufficient samples per category (minimum {MIN_SAMPLES_PER_CLASS} required for stratified training/testing). Too few samples in: {details}."
        )

    n_samples = len(labels)
    n_test = int(round(n_samples * test_size))
    if n_test < len(present_classes) or (n_samples - n_test) < len(present_classes):
        raise ValueError(
            "Insufficient training data to perform a stratified train/test split with at least 1 sample per category in each split."
        )

    min_count = min(counts.values())
    max_count = max(counts.values())
    imbalance_ratio = round(max_count / min_count, 2) if min_count > 0 else 0.0
    missing_categories = [cat for cat in TARGET_CATEGORIES if cat not in counts]

    warnings = []
    if missing_categories:
        warnings.append(
            "Missing target categories in dataset: " + ", ".join(missing_categories)
        )
    if imbalance_ratio > 2.5:
        warnings.append(
            f"Class imbalance detected (max/min ratio {imbalance_ratio}x); LinearSVC class_weight='balanced' was applied."
        )

    return {
        "counts": dict(counts),
        "present_classes": present_classes,
        "missing_categories": missing_categories,
        "imbalance_ratio": imbalance_ratio,
        "warnings": warnings,
    }


def train_and_evaluate_svm(
    csv_path,
    models_dir=DEFAULT_MODELS_DIR,
    test_size=0.2,
    normalize_aliases=True,
    dataset_source=None,
):
    """Train TF-IDF + LinearSVC on a labelled CSV dataset, evaluate on held-out test split, and persist."""
    loaded = load_labelled_dataset(csv_path, normalize_aliases=normalize_aliases)
    validation = validate_training_data(
        loaded["texts"], loaded["labels"], test_size=test_size
    )

    X_train, X_test, y_train, y_test = train_test_split(
        loaded["texts"],
        loaded["labels"],
        test_size=test_size,
        random_state=42,
        stratify=loaded["labels"],
    )

    vectorizer = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        max_features=5000,
        sublinear_tf=True,
    )
    X_train_vec = vectorizer.fit_transform(X_train)
    X_test_vec = vectorizer.transform(X_test)

    if X_train_vec.shape[1] == 0:
        raise ValueError("TF-IDF vocabulary is empty after preprocessing; cannot train SVM.")

    classifier = LinearSVC(class_weight="balanced", random_state=42)
    classifier.fit(X_train_vec, y_train)

    y_pred = classifier.predict(X_test_vec)
    labels_order = validation["present_classes"]

    cm = confusion_matrix(y_test, y_pred, labels=labels_order)
    report_dict = classification_report(
        y_test, y_pred, labels=labels_order, output_dict=True, zero_division=0
    )
    report_text = classification_report(
        y_test, y_pred, labels=labels_order, zero_division=0
    )

    metadata = {
        "pipeline_version": MODEL_PIPELINE_VERSION,
        "algorithm": "LinearSVC + TF-IDF (scikit-learn)",
        "dataset_source": dataset_source or os.path.basename(csv_path),
        "dataset_mtime": os.path.getmtime(csv_path),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "total_usable_samples": loaded["usable_rows"],
        "skipped_unmapped": loaded["skipped_unmapped"],
        "skipped_empty": loaded["skipped_empty"],
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "test_size": test_size,
        "categories": labels_order,
        "missing_categories": validation["missing_categories"],
        "category_counts": validation["counts"],
        "imbalance_ratio": validation["imbalance_ratio"],
        "warnings": validation["warnings"],
        "metrics": {
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "precision": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            "f1_score": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        },
        "confusion_matrix": cm.tolist(),
        "classification_report": report_dict,
        "classification_report_text": report_text,
    }

    os.makedirs(models_dir, exist_ok=True)
    model_path, vec_path, meta_path = _artifact_paths(models_dir)
    joblib.dump(classifier, model_path)
    joblib.dump(vectorizer, vec_path)
    with open(meta_path, "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)

    _MODEL_CACHE.pop(os.path.realpath(models_dir), None)
    return metadata


def get_svm_model_status(models_dir=DEFAULT_MODELS_DIR, dataset_path=None):
    """Inspect whether persisted SVM artifacts exist, are valid, or are outdated."""
    model_path, vec_path, meta_path = _artifact_paths(models_dir)

    if not all(os.path.isfile(p) for p in (model_path, vec_path, meta_path)):
        return {
            "status": "unavailable",
            "available": False,
            "message": "SVM model has not been trained yet. Supply a labelled resume dataset to train it.",
            "metadata": None,
        }

    try:
        with open(meta_path, "r", encoding="utf-8") as handle:
            metadata = json.load(handle)
    except Exception:
        return {
            "status": "corrupted",
            "available": False,
            "message": "SVM metadata file is unreadable or corrupted. Retraining required.",
            "metadata": None,
        }

    if metadata.get("pipeline_version") != MODEL_PIPELINE_VERSION:
        return {
            "status": "outdated",
            "available": False,
            "message": "Saved SVM model belongs to an older pipeline version and should be retrained.",
            "metadata": metadata,
        }

    if dataset_path and os.path.isfile(dataset_path):
        saved_mtime = metadata.get("dataset_mtime")
        if saved_mtime is not None and os.path.getmtime(dataset_path) > float(saved_mtime):
            return {
                "status": "outdated",
                "available": True,
                "message": "Dataset file is newer than the saved SVM model; retraining is recommended.",
                "metadata": metadata,
            }

    return {
        "status": "ready",
        "available": True,
        "message": "Trained SVM classification model is loaded and ready.",
        "metadata": metadata,
    }


def load_svm_artifacts(models_dir=DEFAULT_MODELS_DIR):
    """Load persisted LinearSVC model, TF-IDF vectorizer, and metadata with mtime caching."""
    status_info = get_svm_model_status(models_dir=models_dir)
    if not status_info["available"]:
        return None

    model_path, vec_path, _ = _artifact_paths(models_dir)
    cache_key = os.path.realpath(models_dir)
    model_mtime = os.path.getmtime(model_path)
    vec_mtime = os.path.getmtime(vec_path)

    cached = _MODEL_CACHE.get(cache_key)
    if cached and cached["model_mtime"] == model_mtime and cached["vec_mtime"] == vec_mtime:
        return cached

    try:
        classifier = joblib.load(model_path)
        vectorizer = joblib.load(vec_path)
    except Exception:
        return None

    loaded_bundle = {
        "classifier": classifier,
        "vectorizer": vectorizer,
        "metadata": status_info["metadata"],
        "model_mtime": model_mtime,
        "vec_mtime": vec_mtime,
    }
    _MODEL_CACHE[cache_key] = loaded_bundle
    return loaded_bundle


def predict_resume_category(resume_text, models_dir=DEFAULT_MODELS_DIR):
    """Predict a resume's job category using the persisted LinearSVC model."""
    if not resume_text or not resume_text.strip():
        return {
            "available": False,
            "status": "unreadable_resume",
            "predicted_category": None,
            "message": "Resume text unavailable for classification.",
        }

    bundle = load_svm_artifacts(models_dir=models_dir)
    if not bundle:
        status_info = get_svm_model_status(models_dir=models_dir)
        return {
            "available": False,
            "status": status_info["status"],
            "predicted_category": None,
            "message": status_info["message"],
        }

    cleaned_text = _clean_resume_for_classification(resume_text)
    if not cleaned_text:
        return {
            "available": False,
            "status": "unreadable_resume",
            "predicted_category": None,
            "message": "No meaningful tokens extracted from resume.",
        }

    features = bundle["vectorizer"].transform([cleaned_text])
    predicted_label = str(bundle["classifier"].predict(features)[0])

    return {
        "available": True,
        "status": "ready",
        "predicted_category": predicted_label,
        "message": "Predicted by persisted LinearSVC model.",
    }
