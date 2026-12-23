# ACE bot status

_Updated automatically 2026-12-23 07:02 UTC. Research and forecasting only — no betting._

## Data
| Tour | Results up to | Matches |
|---|---|---|
| ATP | 2026-12-13 | 326,714 |
| WTA | 2026-11-22 | 480,073 |

## Champion models (walk-forward backtest)
| Tour | Version | Trained | Model | Accuracy | Log loss |
|---|---|---|---|---|---|
| ATP | v3 | 2026-12-21 | ensemble | 67.8% | 0.5885 |
| WTA | v4 | 2026-12-21 | ensemble | 67.2% | 0.5995 |

## Live track record (forecasts frozen before the match)
|  | Graded | Accuracy | Log loss |
|---|---|---|---|
| All | 19 | 84.2% | 0.4006 |
| WTA | 19 | 84.2% | 0.4006 |

## Model competition (live, same matches; a challenger replaces the champion only after ≥300 matches and a clear, significant win)
_none yet_

**Drift check WTA:** INSUFFICIENT DATA — n=19

## Recent model changes
- 2026-12-21 05:23: v4 wta: promoted — walk-forward log loss 0.5995 vs champion 0.5995 (different windows; only 0 matches since champion cut-off)
- 2026-12-21 05:21: v3 atp: promoted — walk-forward log loss 0.5885 vs champion 0.5885 (different windows; only 0 matches since champion cut-off)
- 2026-12-15 19:08: v2 wta: promoted — no champion
- 2026-12-15 19:07: v1 atp: promoted — no champion

## Upcoming forecasts
_none yet_

## Recently graded
| Graded | Match | Pick | Prob. | Result |
|---|---|---|---|---|
| 2026-12-20 | Ekaterina Alexandrova vs Joanna Garland | Ekaterina Alexandrova | 82.7% | ✅ |
| 2026-12-19 | Joanna Garland vs Greet Minnen | Greet Minnen | 59.4% | ❌ |
| 2026-12-19 | Ekaterina Alexandrova vs Zhang Shuai | Ekaterina Alexandrova | 76.3% | ✅ |
| 2026-12-18 | Ekaterina Alexandrova vs Alice Tubello | Ekaterina Alexandrova | 92.2% | ✅ |
| 2026-12-18 | Joanna Garland vs Jessika Ponchet | Joanna Garland | 60.1% | ✅ |
| 2026-12-18 | Zhang Shuai vs Jenny Lim | Zhang Shuai | 86.7% | ✅ |
| 2026-12-18 | Lisa Pigato vs Greet Minnen | Greet Minnen | 67.0% | ✅ |
| 2026-12-17 | Alice Tubello vs Sara Sorribes Tormo | Sara Sorribes Tormo | 65.8% | ❌ |
| 2026-12-17 | Ekaterina Alexandrova vs Mia Ristic | Ekaterina Alexandrova | 92.9% | ✅ |
| 2026-12-17 | Jessika Ponchet vs Anna-Lena Friedsam | Jessika Ponchet | 61.9% | ✅ |
| 2026-12-17 | Joanna Garland vs Ekaterine Gorgodze | Joanna Garland | 80.7% | ✅ |
| 2026-12-17 | Zhang Shuai vs Vendula Valdmannova | Zhang Shuai | 62.4% | ✅ |
| 2026-12-16 | Greet Minnen vs Maria Timofeeva | Maria Timofeeva | 58.9% | ❌ |
| 2026-12-16 | Lisa Pigato vs Liv Boulard | Lisa Pigato | 94.7% | ✅ |
| 2026-12-16 | Amandine Monnot vs Jessika Ponchet | Jessika Ponchet | 59.9% | ✅ |

## Latest injury / withdrawal reports (news)
| Date | Player | Type | Report |
|---|---|---|---|
| 2026-11-26 | Jannik Sinner | withdrawal | Jannik Sinner is ruled out of the Australian Open in January following an operation on his knee. |
| 2026-11-26 | Jannik Sinner | withdrawal | Jannik Sinner will miss the Australian Open next year while he recovers from recent right knee surgery. |
| 2026-11-26 | Jannik Sinner | injury | 2 Jannik Sinner missing 2027 Australian Open to rehab knee. |
| 2026-11-24 | Jannik Sinner | injury | Jannik Sinner has undergone a "minor" operation on his bothersome right knee after it didn't respond well enou |
| 2026-11-14 | Karolina Muchova | withdrawal | Karolina Muchova withdraws from WTA Finals due to illness. |
| 2026-11-10 | Jannik Sinner | injury | Jannik Sinner, who has not played since July with a knee injury, said Tuesday he aims to return at an exhibiti |
| 2026-11-07 | Elena Rybakina | withdrawal | 1 Elena Rybakina withdraws from WTA Finals for medical reasons. |
| 2026-10-30 | Leylah Fernandez | withdrawal | 1-ranked player and top seed in the Pan Pacific Open, withdrew from her quarterfinal match on Friday, handing  |
| 2026-10-30 | Elena Rybakina | withdrawal | Elena Rybakina withdraws from Pan Pacific Open quarterfinals, citing injury. |
| 2026-10-20 | Iga Swiatek | withdrawal | Iga Swiatek has withdrawn from the Ningbo Open in China due to a nagging thigh injury and is in jeopardy to ma |

## Research findings (latest per study)
| Study | Run | Significant | Conclusion |
|---|---|---|---|
| news_injury_reports | 2026-12-21 | — | Not testable yet: 14 linked reports collected since 2026-09-13; the feeds only keep recent articles, so history accumulates from now on. Reports are shown on fo |
| weather_conditions:wta | 2026-12-21 | no | On top of Elo alone, adding weather/altitude reduces out-of-sample log loss by 0.00050 (95% CI for the reduction -0.00021 to +0.00127; n=31,091): not detectable |
| weather_conditions:atp | 2026-12-21 | no | On top of Elo alone, adding weather/altitude reduces out-of-sample log loss by 0.00004 (95% CI for the reduction -0.00021 to +0.00029; n=38,523): not detectable |
| travel_jetlag:wta | 2026-12-21 | no | On top of Elo alone, adding travel/jet-lag reduces out-of-sample log loss by 0.00035 (95% CI for the reduction +0.00008 to +0.00060; n=31,091): statistically de |
| travel_jetlag:atp | 2026-12-21 | no | On top of Elo alone, adding travel/jet-lag reduces out-of-sample log loss by 0.00022 (95% CI for the reduction -0.00002 to +0.00048; n=38,523): not detectable.  |
| injury_availability:wta | 2026-12-21 | yes | On top of Elo alone, adding injury/availability history reduces out-of-sample log loss by 0.00114 (95% CI for the reduction +0.00061 to +0.00163; n=31,091): mat |
| injury_availability:atp | 2026-12-21 | no | On top of Elo alone, adding injury/availability history reduces out-of-sample log loss by 0.00163 (95% CI for the reduction +0.00105 to +0.00216; n=38,523): mat |
| weakness_scan:wta | 2026-12-21 | no | No segment shows a systematic bias after FDR correction. |
| weakness_scan:atp | 2026-12-21 | yes | The model underestimates teenagers: they won 47.3% vs 44.0% predicted (n=2410, p=0.0005). |
| ensemble_justification:wta | 2026-12-21 | no | Ensemble 0.5995 vs best single model (bayes_lr) 0.5986: not distinguishable (CI -0.0017 to +0.0001); vs simple average 0.6009: ensemble better. Ensemble at leas |
| ensemble_justification:atp | 2026-12-21 | no | Ensemble 0.5885 vs best single model (bayes_lr) 0.5887: not distinguishable (CI -0.0008 to +0.0014); vs simple average 0.5909: ensemble better. Ensemble at leas |
| market_benchmark:wta | 2026-12-21 | yes | Ensemble minus market log loss: +0.0085 (positive = market better; CI +0.0041 to +0.0131), n=5002. |

## Collectors
| Job | Last result | At (UTC) |
|---|---|---|
| availability | done | 2026-12-23 04:56 |
| fixtures | done | 2026-12-23 07:02 |
| news | done | 2026-12-23 07:02 |
| venues | done | 2026-12-23 04:56 |
| weather | done | 2026-12-23 07:02 |
