# ACE bot status

_Updated automatically 2027-01-02 07:56 UTC. Research and forecasting only — no betting._

## Data
| Tour | Results up to | Matches |
|---|---|---|
| ATP | 2026-12-13 | 326,711 |
| WTA | 2026-11-22 | 480,070 |

## Champion models (walk-forward backtest)
| Tour | Version | Trained | Model | Accuracy | Log loss |
|---|---|---|---|---|---|
| ATP | v5 | 2026-12-28 | ensemble | 67.9% | 0.5885 |
| WTA | v6 | 2026-12-28 | ensemble | 67.1% | 0.5993 |

## Live track record (forecasts frozen before the match)
|  | Graded | Accuracy | Log loss |
|---|---|---|---|
| All | 41 | 75.6% | 0.5020 |
| WTA | 41 | 75.6% | 0.5020 |

## Model competition (live, same matches; a challenger replaces the champion only after ≥300 matches and a clear, significant win)
| Tour | Champion | Challenger | Shared graded | Champion acc. | Challenger acc. | Log-loss diff (− = challenger better) |
|---|---|---|---|---|---|---|
| WTA | v6 | v4 | 22 | 68.2% | 68.2% | +0.0011 |

**Drift check WTA:** OK — live log loss 0.5020 vs backtest 0.5960 (n=41, p=0.926)

## Recent model changes
- 2026-12-28 05:46: v6 wta: promoted — walk-forward log loss 0.5993 vs champion 0.5995 (different windows; only 0 matches since champion cut-off)
- 2026-12-28 05:44: v5 atp: promoted — walk-forward log loss 0.5885 vs champion 0.5885 (different windows; only 0 matches since champion cut-off)
- 2026-12-21 05:23: v4 wta: promoted — walk-forward log loss 0.5995 vs champion 0.5995 (different windows; only 0 matches since champion cut-off)
- 2026-12-21 05:21: v3 atp: promoted — walk-forward log loss 0.5885 vs champion 0.5885 (different windows; only 0 matches since champion cut-off)
- 2026-12-15 19:08: v2 wta: promoted — no champion
- 2026-12-15 19:07: v1 atp: promoted — no champion

## Upcoming forecasts
| Start (UTC) | Tour | Event | Pick | Prob. | Confidence |
|---|---|---|---|---|---|
| 2027-01-02 04:05 | WTA | Brisbane International presented by ANZ | **Maria Timofeeva** vs Jil Teichmann | 64.5% | medium |
| 2027-01-02 04:15 | WTA | ASB Classic | **Emiliana Arango** vs Justina Mikulskyte | 75.8% | high |
| 2027-01-02 22:00 | WTA | ASB Classic | **Mary Stoiana** vs Anna Siskova | 59.3% | medium |
| 2027-01-02 22:00 | WTA | ASB Classic | **Yeonwoo Ku** vs Elizabeth Mandlik | 58.5% | medium |
| 2027-01-02 22:00 | WTA | ASB Classic | **Mai Hontama** vs Guiomar Maristany Zuleta De Reales | 55.7% | low |
| 2027-01-02 23:30 | WTA | ASB Classic | **Lisa Pigato** vs Aishi Das | 87.5% | medium |
| 2027-01-02 23:30 | WTA | ASB Classic | **Oksana Selekhmeteva** vs Caroline Dolehide | 54.5% | low |
| 2027-01-03 02:00 | WTA | Brisbane International presented by ANZ | **Ashlyn Krueger** vs Kimberly Birrell | 68.0% | medium |
| 2027-01-03 05:00 | WTA | Brisbane International presented by ANZ | **Elena-Gabriela Ruse** vs Alycia Parks | 62.8% | medium |
| 2027-01-03 05:00 | WTA | Brisbane International presented by ANZ | **Nikola Bartunkova** vs Magdalena Frech | 68.9% | medium |
| 2027-01-03 05:00 | WTA | Brisbane International presented by ANZ | **Kamilla Rakhimova** vs Daria Kasatkina | 56.9% | low |
| 2027-01-03 05:00 | WTA | Brisbane International presented by ANZ | **Cristina Bucsa** vs Emerson Jones | 61.3% | medium |
| 2027-01-04 05:00 | WTA | ASB Classic | **Iva Jovic** vs Claire Liu | 77.4% | high |
| 2027-01-04 05:00 | WTA | Brisbane International presented by ANZ | **Ann Li** vs Liudmila Samsonova | 58.0% | medium |
| 2027-01-04 05:00 | WTA | ASB Classic | **Katie Volynets** vs Sofia Kenin | 64.4% | medium |
| 2027-01-04 05:00 | WTA | Brisbane International presented by ANZ | **Katie Boulter** vs Tatjana Maria | 63.0% | medium |
| 2027-01-04 05:00 | WTA | Brisbane International presented by ANZ | **Peyton Stearns** vs Zeynep Sonmez | 64.2% | medium |
| 2027-01-04 05:00 | WTA | ASB Classic | **Lanlana Tararudee** vs Kaitlin Quevedo | 57.6% | low |
| 2027-01-04 05:00 | WTA | ASB Classic | **Darja Vidmanova** vs Sinja Kraus | 54.6% | low |
| 2027-01-04 05:00 | WTA | ASB Classic | **Catherine McNally** vs Camila Osorio | 53.0% | low |
| 2027-01-04 05:00 | WTA | ASB Classic | **Tereza Valentova** vs Antonia Ruzic | 65.2% | medium |
| 2027-01-04 05:00 | WTA | ASB Classic | **Sloane Stephens** vs Anna Blinkova | 52.9% | low |
| 2027-01-04 05:00 | WTA | ASB Classic | **Wang Xinyu** vs Julieta Pareja | 81.8% | high |
| 2027-01-04 05:00 | WTA | ASB Classic | **Elina Svitolina** vs Bianca Andreescu | 82.7% | high |
| 2027-01-04 05:00 | WTA | Brisbane International presented by ANZ | **Jasmine Paolini** vs Anhelina Kalinina | 68.7% | medium |

## Recently graded
| Graded | Match | Pick | Prob. | Result |
|---|---|---|---|---|
| 2027-01-02 | Robin Montgomery vs Nadia Podoroska | Robin Montgomery | 53.6% | ❌ |
| 2027-01-02 | Zhang Shuai vs Elizara Yaneva | Zhang Shuai | 60.4% | ✅ |
| 2027-01-02 | Lisa Pigato vs Sara Sorribes Tormo | Sara Sorribes Tormo | 53.6% | ❌ |
| 2027-01-02 | Aishi Das vs Gabriela Knutson | Gabriela Knutson | 78.1% | ❌ |
| 2027-01-02 | Rebecca Sramkova vs Lucia Bronzetti | Rebecca Sramkova | 66.3% | ❌ |
| 2027-01-02 | Oksana Selekhmeteva vs Monique Barry | Oksana Selekhmeteva | 97.3% | ✅ |
| 2027-01-02 | Aliaksandra Sasnovich vs Lizette Cabrera | Aliaksandra Sasnovich | 87.0% | ✅ |
| 2027-01-02 | Olivia Gadecki vs Noma Noha Akugue | Noma Noha Akugue | 59.6% | ✅ |
| 2027-01-02 | Elizabeth Mandlik vs Veronika Erjavec | Elizabeth Mandlik | 51.9% | ✅ |
| 2027-01-02 | Mary Stoiana vs Ekaterine Gorgodze | Mary Stoiana | 83.0% | ✅ |
| 2027-01-02 | Guiomar Maristany Zuleta De Reales vs Elyse Tse | Guiomar Maristany Zuleta De Reales | 89.4% | ✅ |
| 2027-01-02 | Anna-Lena Friedsam vs Anna Siskova | Anna Siskova | 67.9% | ✅ |
| 2027-01-02 | Julia Grabher vs Yeonwoo Ku | Yeonwoo Ku | 61.2% | ✅ |
| 2027-01-01 | Jil Teichmann vs Katarzyna Kawa | Jil Teichmann | 63.1% | ✅ |
| 2027-01-01 | Maria Timofeeva vs Teodora Kostovic | Maria Timofeeva | 73.7% | ✅ |

## Latest injury / withdrawal reports (news)
| Date | Player | Type | Report |
|---|---|---|---|
| 2027-01-02 | Emma Raducanu | injury | Emma Raducanu returns from a near-seven month injury lay-off to help Great Britain start their United Cup camp |
| 2026-12-24 | Jack Draper | injury | Jack Draper decides against making a January comeback from injury at Australian Open. |
| 2026-12-24 | Emma Raducanu | withdrawal | Emma Raducanu , who has also been sidelined since the summer after suffering a stress fracture in her right sh |
| 2026-12-24 | Jack Draper | withdrawal | Jack Draper out of Australian Open, to miss fifth grand slam in a row. |
| 2026-11-26 | Jannik Sinner | withdrawal | Jannik Sinner is ruled out of the Australian Open in January following an operation on his knee. |
| 2026-11-26 | Jannik Sinner | withdrawal | Jannik Sinner will miss the Australian Open next year while he recovers from recent right knee surgery. |
| 2026-11-26 | Jannik Sinner | injury | 2 Jannik Sinner missing 2027 Australian Open to rehab knee. |
| 2026-11-24 | Jannik Sinner | injury | Jannik Sinner has undergone a "minor" operation on his bothersome right knee after it didn't respond well enou |
| 2026-11-14 | Karolina Muchova | withdrawal | Karolina Muchova withdraws from WTA Finals due to illness. |
| 2026-11-10 | Jannik Sinner | injury | Jannik Sinner, who has not played since July with a knee injury, said Tuesday he aims to return at an exhibiti |

## Research findings (latest per study)
| Study | Run | Significant | Conclusion |
|---|---|---|---|
| news_injury_reports | 2026-12-28 | — | Not testable yet: 17 linked reports collected since 2026-09-13; the feeds only keep recent articles, so history accumulates from now on. Reports are shown on fo |
| weather_conditions:wta | 2026-12-28 | no | On top of Elo alone, adding weather/altitude reduces out-of-sample log loss by 0.00050 (95% CI for the reduction -0.00025 to +0.00118; n=31,088): not detectable |
| weather_conditions:atp | 2026-12-28 | no | On top of Elo alone, adding weather/altitude reduces out-of-sample log loss by 0.00004 (95% CI for the reduction -0.00020 to +0.00029; n=38,520): not detectable |
| travel_jetlag:wta | 2026-12-28 | no | On top of Elo alone, adding travel/jet-lag reduces out-of-sample log loss by 0.00035 (95% CI for the reduction +0.00008 to +0.00060; n=31,088): statistically de |
| travel_jetlag:atp | 2026-12-28 | no | On top of Elo alone, adding travel/jet-lag reduces out-of-sample log loss by 0.00022 (95% CI for the reduction -0.00000 to +0.00045; n=38,520): not detectable.  |
| injury_availability:wta | 2026-12-28 | yes | On top of Elo alone, adding injury/availability history reduces out-of-sample log loss by 0.00115 (95% CI for the reduction +0.00060 to +0.00166; n=31,088): mat |
| injury_availability:atp | 2026-12-28 | no | On top of Elo alone, adding injury/availability history reduces out-of-sample log loss by 0.00161 (95% CI for the reduction +0.00108 to +0.00219; n=38,520): mat |
| weakness_scan:wta | 2026-12-28 | no | No segment shows a systematic bias after FDR correction. |
| weakness_scan:atp | 2026-12-28 | yes | The model underestimates teenagers: they won 47.3% vs 44.0% predicted (n=2408, p=0.0003). |
| ensemble_justification:wta | 2026-12-28 | no | Ensemble 0.5993 vs best single model (bayes_lr) 0.5986: not distinguishable (CI -0.0016 to +0.0001); vs simple average 0.6009: ensemble better. Ensemble at leas |
| ensemble_justification:atp | 2026-12-28 | no | Ensemble 0.5885 vs best single model (bayes_lr) 0.5887: not distinguishable (CI -0.0009 to +0.0013); vs simple average 0.5909: ensemble better. Ensemble at leas |
| market_benchmark:wta | 2026-12-28 | yes | Ensemble minus market log loss: +0.0081 (positive = market better; CI +0.0039 to +0.0128), n=5000. |

## Collectors
| Job | Last result | At (UTC) |
|---|---|---|
| availability | done | 2027-01-02 07:56 |
| fixtures | done | 2027-01-02 06:56 |
| news | done | 2027-01-02 07:55 |
| venues | done | 2027-01-02 07:56 |
| weather | done | 2027-01-02 06:56 |
