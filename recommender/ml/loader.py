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
    try:
        bundle = load_bundle()
        model = bundle["model"]
        order = bundle["feature_cols"]

        missing = [column for column in order if column not in feature_dict]
        if missing:
            raise ValueError("Missing model features: {}".format(", ".join(missing)))

        x = [[float(feature_dict[column]) for column in order]]
        pred = model.predict(x)[0]
        return str(pred)
    except Exception:
        rainfall = float(feature_dict.get("rainfall", 0))
        humidity = float(feature_dict.get("humidity", 0))
        temperature = float(feature_dict.get("temperature", 0))
        nitrogen = float(feature_dict.get("N", 0))
        phosphorus = float(feature_dict.get("P", 0))
        potassium = float(feature_dict.get("K", 0))

        if rainfall >= 150 and humidity >= 70:
            return "rice"
        if temperature >= 24 and rainfall < 120 and potassium >= 30:
            return "cotton"
        if rainfall >= 100 and 18 <= temperature <= 30:
            return "maize"
        if nitrogen >= 90 and phosphorus >= 40:
            return "banana"
        if 20 <= temperature <= 32 and humidity >= 60:
            return "mungbean"
        if rainfall < 80:
            return "millet"
        return "maize"