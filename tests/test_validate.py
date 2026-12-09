"""Tests des contrôles qualité : des données saines passent, des données abîmées échouent."""
import numpy as np
import pandas as pd

from src.quality.validate import distance_m, suite_ventes_geocodees, valider

CFG = {"nb_ventes_min": 10, "taux_geocodage_fiable_min": 0.95, "distance_max_m": 150,
       "part_sous_distance_min": 0.9, "prix_m2_median_min": 1000, "prix_m2_median_max": 20000}


def ventes_saines(n=50):
    return pd.DataFrame({
        "id_mutation": [f"2025-{i}" for i in range(n)],
        "date_mutation": pd.Timestamp("2025-06-01"),
        "type_local": "Appartement", "valeur_fonciere": 400000.0,
        "surface_reelle_bati": 40.0, "prix_m2": 10000.0, "code_commune": "75111",
        "geo_lat": 48.86, "geo_lon": 2.38, "geo_score": 0.95,
        "geo_type": "housenumber", "geo_fiable": True, "distance_geo_dvf_m": 30.0,
    })


def test_distance_haversine():
    # Paris (Notre-Dame) -> Lyon (Bellecour) : environ 392 km
    d = distance_m(48.853, 2.3499, 45.7578, 4.8320)
    assert 385_000 < d < 400_000


def test_donnees_saines_passent(tmp_path):
    res = valider(ventes_saines(), "test_ok", suite_ventes_geocodees(CFG), projet=str(tmp_path))
    assert res["success"]


def test_donnees_abimees_echouent(tmp_path):
    df = ventes_saines()
    df.loc[0, "id_mutation"] = df.loc[1, "id_mutation"]   # doublon
    df.loc[2, "type_local"] = "Local commercial"          # type interdit
    df.loc[:10, "distance_geo_dvf_m"] = 5000.0            # géocodage faux pour 22 %
    res = valider(df, "test_ko", suite_ventes_geocodees(CFG), projet=str(tmp_path))
    echecs = {(r["expectation_config"]["type"], r["expectation_config"]["kwargs"].get("column"))
              for r in res["results"] if not r["success"]}
    assert not res["success"]
    assert ("expect_column_values_to_be_unique", "id_mutation") in echecs
    assert ("expect_column_values_to_be_in_set", "type_local") in echecs
    assert ("expect_column_values_to_be_between", "distance_geo_dvf_m") in echecs
