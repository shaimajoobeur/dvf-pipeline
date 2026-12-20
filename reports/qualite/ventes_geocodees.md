# Rapport qualité — suite `ventes_geocodees`

- **Statut global : ✅ SUCCÈS**
- Contrôles réussis : 17 / 17 (100.0 %)
- Ventes contrôlées : 27203
- Distance médiane géocodage ↔ parcelle DVF : 16 m
- Part à moins de 150 m : 97.5%

| Contrôle | Colonne | Résultat | Valeurs hors règle |
|---|---|---|---|
| expect_table_row_count_to_be_between | — | ✅ | observé : 27203 |
| expect_table_columns_to_match_set | — | ✅ | observé : 26 colonnes |
| expect_column_values_to_not_be_null | id_mutation | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_unique | id_mutation | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_in_set | type_local | ✅ | 0 (0.00 %) |
| expect_column_values_to_not_be_null | prix_m2 | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | prix_m2 | ✅ | 0 (0.00 %) |
| expect_column_median_to_be_between | prix_m2 | ✅ | observé : 9703.7 |
| expect_column_values_to_be_between | surface_reelle_bati | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | valeur_fonciere | ✅ | 0 (0.00 %) |
| expect_column_values_to_not_be_null | date_mutation | ✅ | 0 (0.00 %) |
| expect_column_values_to_match_regex | code_commune | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | geo_score | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_in_set | geo_fiable | ✅ | 45 (0.17 %) |
| expect_column_values_to_be_between | geo_lat | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | geo_lon | ✅ | 0 (0.00 %) |
| expect_column_values_to_be_between | distance_geo_dvf_m | ✅ | 668 (2.46 %) |
