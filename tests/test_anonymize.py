"""Tests de l'étape RGPD : aucune donnée identifiante en sortie, k-anonymat respecté."""
import pandas as pd

from src.quality.validate import COLONNES_AUTORISEES_SORTIE
from src.transform.anonymize import anonymiser, grille, pseudonymiser

CFG = {"taille_case_m": 500, "periode": "Q", "k_anonymat": 5, "arrondi_prix_m2": 10}
CLE = b"cle-de-test"


def ventes(n, lat=48.8600, lon=2.3500, date="2025-02-10", prefixe="A"):
    return pd.DataFrame({
        "id_mutation": [f"{prefixe}{i}" for i in range(n)],
        "date_mutation": pd.Timestamp(date), "type_local": "Appartement",
        "code_commune": "75104", "adresse_numero": "12", "adresse_nom_voie": "RUE X",
        "id_parcelle": "75104000AJ0071", "valeur_fonciere": 400000.0,
        "surface_reelle_bati": 40.0, "nombre_pieces_principales": 2.0,
        "surface_terrain": pd.NA, "prix_m2": 10004.0,
        "geo_lat": lat, "geo_lon": lon, "dvf_lat": lat, "dvf_lon": lon,
        "geo_fiable": True, "geo_label": "12 Rue X 75004 Paris",
    })


def test_sortie_sans_donnees_identifiantes():
    sortie, _ = anonymiser(ventes(10), CFG, 150, CLE)
    assert list(sortie.columns) == COLONNES_AUTORISEES_SORTIE
    for interdit in ["adresse_numero", "adresse_nom_voie", "id_parcelle", "id_mutation",
                     "geo_lat", "geo_lon", "dvf_lat", "dvf_lon", "geo_label",
                     "valeur_fonciere", "date_mutation"]:
        assert interdit not in sortie.columns
    assert (sortie["periode"] == "2025Q1").all()
    assert (sortie["prix_m2"] == 10000).all()               # arrondi à 10 €


def test_k_anonymat_supprime_les_petits_groupes():
    df = pd.concat([ventes(6, prefixe="A"),                  # groupe de 6 -> gardé
                    ventes(3, lat=48.90, prefixe="B")])      # groupe de 3 -> supprimé
    sortie, stats = anonymiser(df, CFG, 150, CLE)
    assert len(sortie) == 6
    assert stats["retirees_k_anonymat"] == 3


def test_geocodage_incoherent_exclu():
    df = ventes(6)
    df.loc[0, "dvf_lat"] = 48.95                            # 10 km d'écart
    _, stats = anonymiser(df, CFG, 150, CLE)
    assert stats["retirees_geocodage_non_fiable_ou_incoherent"] == 1


def test_pseudonymisation_stable_et_dependante_de_la_cle():
    s = pd.Series(["2025-1", "2025-2"])
    a, b = pseudonymiser(s, CLE), pseudonymiser(s, CLE)
    assert a.tolist() == b.tolist()                          # reproductible (DVC)
    assert a.tolist() != pseudonymiser(s, b"autre-cle").tolist()
    assert a.str.fullmatch(r"[0-9a-f]{16}").all()


def test_grille_meme_case_pour_points_proches():
    g = grille(pd.Series([48.86000, 48.86010]), pd.Series([2.35000, 2.35010]), 500)
    assert g["case_id"].nunique() == 1
