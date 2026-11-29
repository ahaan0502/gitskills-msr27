# E5-r01-primary

Status: complete for the primary body-prose analysis; Steps 1-8 complete.

## Run identity

- Experiment: E5
- Purpose: Primary topic coverage and semantic-diversity analysis
- Parent run: —
- Triggering experiment: —
- Data revision: GitSkills pinned revision documented in the project README
- Methodology: [E5 experiment plan](../../experiments/E5.md)
- Output directory: `outputs/runs/E5-r01-primary/`

This record will contain the frozen population, embedding/model version, parameters, validation, results, and limitations for this run only. Step 1 is complete; no embeddings or clusters have been generated.

## Step 1 - freeze inputs and denominators

The inventory implementation is [scripts/34_e5_input_inventory.py](../../../scripts/34_e5_input_inventory.py). It records aggregate-only schema, representative and occurrence counts, dated cohorts, usable text views, language availability, text statuses, flags, repository-cap counts, and location strata under `outputs/runs/E5-r01-primary/step1_input_inventory/`.

The frozen population contains 1,877,981 distinct representatives and 3,797,117 artifact occurrences. The ten E0-valid cohorts contain 457,985 representatives, with cohort sizes 1,265, 3,578, 6,615, 20,918, 49,234, 78,540, 84,062, 86,254, 85,855, and 41,664. The smallest cohort fixes the planned equal-sized sample at 1,265 representatives per cohort. Usable body prose is available for 1,819,558 representatives; usable descriptions for 1,653,741; and usable combined views for 1,825,568. E1 language labels are known for 1,815,702 bodies and 1,626,960 descriptions.

Step 1 is complete. The Step 2 section below records the embedding infrastructure.

## Step 2 - install and pin embedding infrastructure

The versioned embedding helpers are in [src/gitskills/semantic.py](../../../src/gitskills/semantic.py), the validator is [scripts/35_e5_validate_embedding.py](../../../scripts/35_e5_validate_embedding.py), and fixtures are in [tests/test_semantic.py](../../../tests/test_semantic.py). The selected model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` at revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, producing 384-dimensional vectors. Direct dependencies are pinned to `sentence-transformers==6.3.0` and `scikit-learn==1.9.1`; the validation environment uses CPU `torch==2.15.0+cpu`.

Documents use deterministic 256-word windows with 32-word overlap. Chunk embeddings are mean-pooled and L2-normalized. Five fixture tests passed, and local inference validated finite 384-dimensional unit vectors for two nonempty multilingual fixtures while correctly returning no vector for empty text. Metadata is recorded under `outputs/runs/E5-r01-primary/step2_embedding_infrastructure/`. Step 2 is complete.

## Step 3 - durable representative embeddings

The initial builder is [scripts/36_e5_build_embeddings.py](../../../scripts/36_e5_build_embeddings.py). Its first single-worker launch and a larger single-worker batch launch were stopped after throughput estimates showed an impractically long CPU runtime. The first four-worker launch using the v1 model also reached only about 1.2% in ten minutes and was stopped; its partial output is not used. The revised method will benchmark a smaller multilingual model on a fixed 5,000-row sample, pin the selected v2 revision, and then use [scripts/37_e5_build_embeddings_parallel.py](../../../scripts/37_e5_build_embeddings_parallel.py) with four external workers, two Torch threads per worker, durable worker parts, worker status JSON, and a parent progress/completion marker. The primary view remains `body_prose`; description and combined views remain separate planned sensitivity runs.

Step 3 is paused for local CPU execution and the Colab attempt has been abandoned after usage was exhausted. The 5,000-row benchmark found v1 throughput of 12.282 rows/sec and candidate v2 throughput of 2.706 rows/sec. The v2 vectors were 384-dimensional, unit-normalized, and exactly repeatable, but nearest-neighbor overlap with v1 was only 16.3%; v2 is rejected. An ONNX/Optimum attempt failed during model loading because the backend was incompatible with the pinned Transformers/Sentence-Transformers stack, so the environment was restored to the known-good v1 Torch stack. The bounded v1 attempt improved throughput from 11.959 to 19.616 rows/sec (1.64x) and was exactly repeatable, but nearest-neighbor overlap with the full-window representation was only 20.44%. It is rejected for the primary analysis; partial outputs from prior launches are not used. The approved local method is the unchanged full-window v1 builder with `--device cpu --max-shards 1`; no full local run has completed yet.

Shard 0 completed with the original local settings at approximately 4.8 rows/sec. Shard 1 completed with `batch_size=512`, `model_batch_size=256`, and `torch_threads=8` at approximately 8.7 rows/sec, an approximately 1.8x sustained improvement without an out-of-memory failure. The larger configuration is selected for shards 2-15.

The sequential local run completed all 16 shards. The final completion marker reports 1,877,981 processed rows, 1,864,319 rows with embeddings, 384-dimensional vectors, CPU execution, and 13,795.39 seconds of elapsed processing time. The merged embedding table is ignored and remains outside version control. E5 Step 3 is complete.

Step 4 validation passed with `scripts/42_e5_validate_embeddings.py`. The output has 1,877,981 rows and distinct keys matching the input, 1,864,319 non-null vectors, 13,662 null vectors, zero dimension/finite-value/norm failures, zero missing or extra keys, expected version/view metadata, explicit language unknowns, and no raw-text columns. E5 Step 4 is complete; Steps 5-8 have not started.

Step 5 fit the preregistered cluster grid with `scripts/43_e5_fit_clusters.py`. The training sample contains 12,630 representatives: 1,263 from each dated cohort, excluding `other_or_undated` because it is outside the temporal population. Models used `k ∈ {16, 32, 64, 128}`, seeds `{17, 29, 41}`, batch size 1,024, and 200 maximum iterations. The primary model is `k=64`, seed 17. No empty clusters occurred; however, `k=64` ARI stability across seeds ranged from 0.271 to 0.283. E5 Step 5 is complete; Steps 6-8 have not started.

Step 6 used `scripts/44_e5_cohort_diversity.py` to compute exact within-cohort distances for 7,969,530 pairs, fixed-budget between-cohort distances for 45 cohort pairs, and cluster concentration metrics for all planned `k`/seed combinations. The aggregate outputs are ignored under `outputs/runs/E5-r01-primary/step6_cohort_diversity/`. E5 Step 6 is complete; Steps 7-8 have not started.

Step 7 used `scripts/45_e5_topic_growth_sensitivities.py` to assign 453,024 dated usable body-prose representatives to the fixed primary cluster model and compute cluster prevalence over time. With a 1% support threshold and 1 percentage-point prevalence-delta threshold, the results classified 9 clusters as declining, 5 persistent, 5 rising, and 45 mixed or low-support. Available body-view sensitivities were computed for flags, repository rank, location, and known body language; other text-view and copy-inclusive sensitivities are deferred. E5 Step 7 is complete; Step 8 has not started.

Step 8 synthesized the primary body-prose results. Exact within-cohort distances had mean 0.6244 and median 0.6243; between-cohort median distances ranged from 0.5841 to 0.6586. Primary `k=64`, seed 17, normalized entropy averaged 0.9197, effective cluster count averaged 45.9, and 30-35 clusters covered 80% of cohort samples. The run is complete for the primary body-prose analysis. Description-only, combined-view, and copy-inclusive sensitivity runs remain deferred and must not be silently interpreted as completed.

## Planned execution

E5 follows the project plan's topic-coverage and semantic-diversity objective. The primary unit will be one distinct representative, with the ten E0-valid cohorts used for temporal comparisons. Body prose is the primary embedding view; description-only and description-plus-body views are sensitivities. Copy-inclusive occurrences, E0 catalog/template/bulk exclusions, repository caps, location strata, and supported language groups will remain separate populations.

The planned model is a pinned multilingual Sentence-Transformers model, initially `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`; the exact revision, dependency versions, device, dimension, batching, chunking, pooling, normalization, and seeds must be recorded before execution. Long text will use deterministic windows whose embeddings are mean-pooled into one normalized representative vector. Raw text and nearest-neighbor examples remain transient or ignored.

The execution will freeze denominators, build durable sharded embeddings, validate dimensions/finite values/norms and stable joins, fit a primary `k=64` clustering model with a preregistered `k` grid and fixed-seed stability checks, and compare equal-sized cohort samples of 1,265 representatives. It will report within/between cosine distances, cluster and normalized entropy, effective cluster count, clusters covering 80% of skills, and supported topic-growth categories. All long-running outputs will use completion markers under `outputs/runs/E5-r01-primary/`; no generated data will be committed.

E5 will not claim that clusters are human-labeled topics or that embedding similarity establishes causality, common authorship, or semantic equivalence. The primary analysis must report model, language, text-view, sampling, cluster-choice, copied-content, repository-concentration, partial-July, and embedding-quality limitations before E6.
