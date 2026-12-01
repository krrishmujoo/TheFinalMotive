from pathlib import Path
import pickle
import numpy as np
import pandas as pd
from scipy.sparse import load_npz


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = PROJECT_ROOT / "artifacts"


def load_artifacts(artifact_dir=None):
    """Load the runtime artifacts; defaults to the Retailrocket ones in artifacts/."""
    directory = Path(artifact_dir) if artifact_dir is not None else ARTIFACT_DIR
    artifacts = {}

    artifacts["normalized_item_matrix"] = load_npz(
        directory / "normalized_item_matrix.npz"
    )

    artifacts["item_ids"] = np.load(
        directory / "item_ids.npy"
    )

    with open(
        directory / "item_to_index.pkl",
        "rb"
    ) as f:
        artifacts["item_to_index"] = pickle.load(f)

    with open(
        directory / "weighted_popularity.pkl",
        "rb"
    ) as f:
        artifacts["weighted_popularity"] = pickle.load(f)

    with open(
        directory / "user_history_count.pkl",
        "rb"
    ) as f:
        artifacts["user_history_count"] = pickle.load(f)

    with open(
        directory / "content_neighbors.pkl",
        "rb"
    ) as f:
        artifacts["content_neighbors"] = pickle.load(f)

    artifacts["user_item_strength"] = pd.read_pickle(
        directory / "user_item_strength.pkl"
    )

    return artifacts