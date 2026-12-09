# Rapport qualité — suite `sortie_rgpd`

- **Statut global : ✅ SUCCÈS**
- Contrôles réussis : 11 / 11 (100.0 %)
- Ventes en sortie : 25968
- Colonnes en sortie : id_vente, periode, annee, type_local, code_commune, case_id, case_lat, case_lon, surface_reelle_bati, nombre_pieces_principales, surface_terrain, prix_m2
- Taille minimale d'un groupe (k-anonymat) : 5

| Contrôle | Colonne | Résultat | Valeurs hors règle |
|---|---|---|---|
| expect_table_row_count_to_be_between | — | ✅ | observé : 25968 |
| expect_table_columns_to_match_set | — | ✅ | observé : 13 colonnes |
| expect_column_values_to_be_between | taille_groupe_k | ✅ | 0 (0.00 %) |
| expect_column_values_to_match_regex | periode | ✅ | 0 (0.00 %) |
| expect_column_values_to_match_regex | id_vente | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_unique | id_vente | ✅ | 0 (0.00 %) |
| expect_column_values_to_not_be_null | prix_m2 | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | prix_m2 | ✅ | 0 (0.00 %) |
| expect_column_median_to_be_between | prix_m2 | ✅ | observé : 9680.0 |
| expect_column_values_to_be_in_set | type_local | ✅ | 0 (0.00 %) |
| expect_column_values_to_not_be_null | case_id | ✅ | 0 (0.00 %) |
