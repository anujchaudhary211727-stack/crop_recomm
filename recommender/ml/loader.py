import os
import pickle
from functools import lru_cache
from django.conf import settings


@lru_cache(maxsize=1)
def load_bundle():
    pkl_path = os.path.join(
        settings.BASE_DIR,
        'recommender',
        'ml',
        'crop_recommendation_RF.pkl'
    )

    with open(pkl_path, 'rb') as f:
        bundle = pickle.load(f)

    assert "model" in bundle and "feature_cols" in bundle, "Invalid model bundle structure"
    return bundle

def predict_one(feature_dict):
    bundle = load_bundle()

    model = bundle["model"]
    order = bundle["feature_cols"]

    missing = [column for column in order if column not in feature_dict]
    if missing:
        raise ValueError("Missing model features: {}".format(", ".join(missing)))

    x = [[float(feature_dict[column]) for column in order]]
    pred = model.predict(x)[0]

    return str(pred)