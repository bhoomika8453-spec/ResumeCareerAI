import argparse
import json
import sys

from backend.services.svm_classifier import (
    DEFAULT_MODELS_DIR,
    TARGET_CATEGORIES,
    train_and_evaluate_svm,
)


def main():
    parser = argparse.ArgumentParser(
        description="Train and evaluate the LinearSVC resume classification model."
    )
    parser.add_argument(
        "--dataset",
        required=True,
        help="Path to a labelled CSV file containing Category and Resume columns.",
    )
    parser.add_argument(
        "--models-dir",
        default=DEFAULT_MODELS_DIR,
        help="Directory where trained model artifacts will be saved (default: ml_models).",
    )
    parser.add_argument(
        "--test-size",
        type=float,
        default=0.2,
        help="Fraction of labelled data held out for testing (default: 0.2).",
    )
    parser.add_argument(
        "--strict-labels",
        action="store_true",
        help="Disable alias mapping (e.g. 'Data Science' -> 'Data Scientist').",
    )

    args = parser.parse_args()

    print("Target Categories:", ", ".join(TARGET_CATEGORIES))
    try:
        metadata = train_and_evaluate_svm(
            csv_path=args.dataset,
            models_dir=args.models_dir,
            test_size=args.test_size,
            normalize_aliases=not args.strict_labels,
        )
    except ValueError as exc:
        print(f"Training aborted: {exc}", file=sys.stderr)
        sys.exit(1)

    print("\nTraining & Held-Out Test Evaluation Complete")
    print(f"Dataset Source   : {metadata['dataset_source']}")
    print(f"Usable Samples   : {metadata['total_usable_samples']} (Train: {metadata['train_samples']}, Test: {metadata['test_samples']})")
    print(f"Category Counts  : {json.dumps(metadata['category_counts'])}")
    print(f"Accuracy         : {metadata['metrics']['accuracy']:.4f}")
    print(f"Precision        : {metadata['metrics']['precision']:.4f}")
    print(f"Recall           : {metadata['metrics']['recall']:.4f}")
    print(f"F1-Score         : {metadata['metrics']['f1_score']:.4f}")
    if metadata["warnings"]:
        print("\nWarnings:")
        for warning in metadata["warnings"]:
            print(f" - {warning}")
    print("\nClassification Report (Test Split):")
    print(metadata["classification_report_text"])


if __name__ == "__main__":
    main()
