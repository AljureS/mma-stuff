# Evaluación real del modelo UFC

**Conclusión:** Con data/fights.csv, XGBoost acertó 1132/1768 peleas de test (64.03 %; IC 95 % de Wilson 61.76 %–66.23 %). Es una medición temporal sobre peleas UFC; el modelo anterior no se evaluó aquí.

## Datos y cortes

- Fuente de peleas: `data/fights.csv`; datos estáticos: `data/fighters_static.csv`. Estas cifras corresponden solo a esos archivos.
- Filas totales: 8974; evaluables: 8817; excluidas draw: 66, NC: 91, pending: 0.
- Rango de peleas disputadas: 1994-03-11 a 2026-10-31.
- Train: 1994-03-11 a 2019-10-18 (n=5283); validación: 2019-10-26 a 2023-06-17 (n=1766); test: 2023-06-24 a 2026-10-31 (n=1768).
- Cortes: validación desde 2019-10-26; test desde 2023-06-24. Fechas completas, sin solapamiento.
- Train duplicado en ambos órdenes; validación y test con orientación aleatoria 50/50, semilla 20261014. Early stopping solo con validación.

## Resultados en el mismo test

| Modelo | n | Accuracy [IC 95 %] | Log-loss | Brier | AUC | Δ accuracy XGB − fila [IC bootstrap] | McNemar p |
|---|---:|---:|---:|---:|---:|---:|---:|
| xgboost | 1768 | 64.03 % [61.76 %, 66.23 %] | 0.6455 | 0.2269 | 0.6829 | — | — |
| logistica | 1768 | 62.56 % [60.28 %, 64.78 %] | 0.6469 | 0.2274 | 0.6761 | 1.47 % [-0.45 %, 3.39 %] | 0.1528 |
| siempre_f1 | 1768 | 50.00 % [47.67 %, 52.33 %] | — | — | — | 14.03 % [10.75 %, 17.19 %] | 0.0000 |
| clase_mayoritaria | 1768 | 50.00 % [47.67 %, 52.33 %] | — | — | — | 14.03 % [10.75 %, 17.19 %] | 0.0000 |
| mejor_win_rate_smooth | 1768 | 60.52 % [58.22 %, 62.77 %] | — | — | — | 3.51 % [1.07 %, 6.00 %] | 0.0055 |
| mas_victorias_ufc | 1768 | 48.13 % [45.81 %, 50.46 %] | — | — | — | 15.89 % [12.61 %, 19.17 %] | 0.0000 |
| mas_joven | 1768 | 59.95 % [57.65 %, 62.21 %] | — | — | — | 4.07 % [1.64 %, 6.50 %] | 0.0013 |
| mayor_racha | 1768 | 57.69 % [55.38 %, 59.98 %] | — | — | — | 6.33 % [3.51 %, 9.16 %] | 0.0000 |
| mayor_alcance | 1768 | 50.68 % [48.35 %, 53.01 %] | — | — | — | 13.35 % [10.29 %, 16.35 %] | 0.0000 |

Bootstrap pareado: 10 000 remuestreos de peleas, semilla 20261012. McNemar exacto de dos colas.

## Era moderna y simetría

- era_moderna_2024: n=1500, accuracy=63.93 % [IC 61.47 %, 66.32 %], log-loss=0.6449, Brier=0.2267, AUC=0.6832.
- simetrizada: n=1768, accuracy=64.59 % [IC 62.33 %, 66.79 %], log-loss=0.6454, Brier=0.2268, AUC=0.6835.

La predicción simetrizada es (p(A,B) + 1 − p(B,A))/2; es una métrica secundaria.

## Calibración (10 bins)

### xgboost

| Bin de p | n | p media | Frecuencia observada |
|---|---:|---:|---:|
| 0.0–0.1 | 0 | — | — |
| 0.1–0.2 | 2 | 0.1906 | 0.0000 |
| 0.2–0.3 | 64 | 0.2667 | 0.2500 |
| 0.3–0.4 | 293 | 0.3593 | 0.3140 |
| 0.4–0.5 | 519 | 0.4515 | 0.3988 |
| 0.5–0.6 | 541 | 0.5488 | 0.5693 |
| 0.6–0.7 | 270 | 0.6429 | 0.7370 |
| 0.7–0.8 | 73 | 0.7383 | 0.7808 |
| 0.8–0.9 | 5 | 0.8115 | 0.8000 |
| 0.9–1.0 | 1 | 0.9230 | 1.0000 |

### logistica

| Bin de p | n | p media | Frecuencia observada |
|---|---:|---:|---:|
| 0.0–0.1 | 0 | — | — |
| 0.1–0.2 | 12 | 0.1596 | 0.2500 |
| 0.2–0.3 | 123 | 0.2584 | 0.2927 |
| 0.3–0.4 | 320 | 0.3576 | 0.3156 |
| 0.4–0.5 | 441 | 0.4527 | 0.4467 |
| 0.5–0.6 | 421 | 0.5499 | 0.5463 |
| 0.6–0.7 | 315 | 0.6431 | 0.6762 |
| 0.7–0.8 | 121 | 0.7396 | 0.7686 |
| 0.8–0.9 | 15 | 0.8277 | 0.7333 |
| 0.9–1.0 | 0 | — | — |

## Importancia XGBoost (total_gain)

| Feature | Total gain |
|---|---:|
| reach_cm_diff | 11295.9111 |
| reach_cm_a | 8359.3506 |
| reach_cm_b | 8178.7446 |
| age_at_fight_diff | 4684.9106 |
| win_rate_smooth_diff | 3286.0967 |
| avg_str_absorbed_diff | 2843.8181 |
| age_at_fight_b | 2669.0715 |
| age_at_fight_a | 2463.0005 |
| avg_str_landed_diff | 2337.1797 |
| avg_td_landed_diff | 2219.1201 |
| opp_quality_diff | 2059.0049 |
| ufc_wins_diff | 1990.7959 |
| avg_td_absorbed_diff | 1291.2625 |
| days_since_last_fight_diff | 1277.6235 |
| avg_fight_seconds_diff | 1195.7036 |

## Límites

- Sin cuotas históricas: no se puede comparar contra favoritos de apuestas.
- Sensibilidad al orden A/B: con los lados invertidos el ganador cambia en 83/1768 peleas y la accuracy pasa de 64.03 % a 64.65 %; para inferencia usar la predicción simetrizada (64.59 % aquí), que es lo que hace `scripts/predict_fight.py`.
- Wilson y el bootstrap pareado suponen peleas independientes; las peleas de una misma noche y los peleadores repetidos no lo son. Bootstrap remuestreando noches completas (145 fechas, B=10000): IC 95 % 61.85 %–66.25 %. El supuesto sobre peleadores repetidos sigue sin cubrirse.
- `siempre_f1` y `clase_mayoritaria` son el mismo control de orientación: en train el ganador siempre va listado primero, así que la clase mayoritaria es f1, y con orientación 50/50 exacta en test ambas dan 50 % por construcción.
- Si este mismo test se evaluó en más de una corrida (p. ej. con distintos insumos), hay que declararlo: ya no es un holdout intacto y la confirmación final requiere un periodo nuevo.
- Insumos fijados: SHA-256 de peleas `3fc63fb2c2498b5e…` y de peleadores `76e7fb21d456ddd6…`; versiones en `metrics.json`.
- El estado usa solo peleas UFC presentes en este dataset; peleas de otras promociones no cuentan. La primera pelea observada se trata como debut UFC.
- DOB faltante en 1/1768 peleas de test (al menos un lado; 0.06 %). XGBoost recibe NaN; la logística imputa con mediana de train.
- Columnas sin ningún dato en train, excluidas solo de la logística porque no existe mediana de train: ninguna.
- Altura, alcance, stance y DOB salen del perfil ACTUAL de UFCStats y se tratan como constantes. DOB lo es; no hay evidencia de cuándo se midieron altura/alcance/stance para peleas antiguas (sensibilidad sin esas columnas: pendiente). Los demás agregados del perfil se excluyeron.
- Las estadísticas de cada combate se incorporan al estado solo después de crear sus features. Draw/NC cuentan como peleas disputadas, pero no como victorias o derrotas.
- La muestra incompleta de eventos puede subestimar experiencia y calidad de rivales; el reporte depende de la cobertura del CSV.
