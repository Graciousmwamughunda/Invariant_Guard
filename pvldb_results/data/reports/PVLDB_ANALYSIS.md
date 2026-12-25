# PVLDB evaluation — false positives/negatives, baseline tuning, bootstrap intervals, cost

Built by `scripts/pvldb_analysis.py` from the raw results of this run only.  Statement level, invariants on every relation the statement can change; *defer* = decided by the trial run.

## E14 False negatives (unsafe admissions) and false positives (false rejections)

Summed over K.  FN = violating statement executed without a trial; FP = safe statement blocked.  Wilson 95 % upper bound shown for the FN rate (an observed 0 is not a proof of 0).

| workload | source | guard | statements×K | violating | FN | FN rate (95 % hi) | FP | FP rate | decided |
|---|---|---|---|---|---|---|---|---|---|
| imdb | template | original | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 3.8% |
| imdb | template | fixed | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 3.8% |
| imdb | template | all | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 8.1% |
| imdb | template | all+probe | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 95.3% |
| imdb | template | baseline-pessbound | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 7.8% |
| imdb | template | all+pessbound | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 8.1% |
| imdb | template | baseline-explain | 1,600 | 933 | 334 | 35.80% (38.93%) | 185 | 27.74% | 100.0% |
| imdb | template | baseline-lint-where | 1,600 | 933 | 933 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| imdb | template | baseline-lint-key | 1,600 | 933 | 345 | 36.98% (40.12%) | 512 | 76.76% | 100.0% |
| imdb | template | baseline-shadow-only | 1,600 | 933 | 0 | 0.00% (0.41%) | 0 | 0.00% | 0.0% |
| se-dba | template | original | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 2.5% |
| se-dba | template | fixed | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 2.5% |
| se-dba | template | all | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 16.3% |
| se-dba | template | all+probe | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 99.3% |
| se-dba | template | baseline-pessbound | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 10.5% |
| se-dba | template | all+pessbound | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 16.6% |
| se-dba | template | baseline-explain | 1,600 | 755 | 174 | 23.05% (26.18%) | 131 | 15.50% | 100.0% |
| se-dba | template | baseline-lint-where | 1,600 | 755 | 755 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-dba | template | baseline-lint-key | 1,600 | 755 | 168 | 22.25% (25.35%) | 613 | 72.54% | 100.0% |
| se-dba | template | baseline-shadow-only | 1,600 | 755 | 0 | 0.00% (0.51%) | 0 | 0.00% | 0.0% |
| se-superuser | template | original | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 2.5% |
| se-superuser | template | fixed | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 2.5% |
| se-superuser | template | all | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 13.5% |
| se-superuser | template | all+probe | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 88.3% |
| se-superuser | template | baseline-pessbound | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 9.1% |
| se-superuser | template | all+pessbound | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 14.1% |
| se-superuser | template | baseline-explain | 1,600 | 861 | 152 | 17.65% (20.34%) | 133 | 18.00% | 100.0% |
| se-superuser | template | baseline-lint-where | 1,600 | 861 | 861 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-superuser | template | baseline-lint-key | 1,600 | 861 | 168 | 19.51% (22.29%) | 507 | 68.61% | 100.0% |
| se-superuser | template | baseline-shadow-only | 1,600 | 861 | 0 | 0.00% (0.44%) | 0 | 0.00% | 0.0% |
| se-unix | template | original | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 2.5% |
| se-unix | template | fixed | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 2.5% |
| se-unix | template | all | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 13.2% |
| se-unix | template | all+probe | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 96.6% |
| se-unix | template | baseline-pessbound | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 9.4% |
| se-unix | template | all+pessbound | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 13.6% |
| se-unix | template | baseline-explain | 1,600 | 823 | 169 | 20.53% (23.43%) | 150 | 19.31% | 100.0% |
| se-unix | template | baseline-lint-where | 1,600 | 823 | 823 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-unix | template | baseline-lint-key | 1,600 | 823 | 170 | 20.66% (23.56%) | 547 | 70.40% | 100.0% |
| se-unix | template | baseline-shadow-only | 1,600 | 823 | 0 | 0.00% (0.46%) | 0 | 0.00% | 0.0% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | original | 740 | 389 | 0 | 0.00% (0.98%) | 0 | 0.00% | 1.5% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 740 | 389 | 0 | 0.00% (0.98%) | 0 | 0.00% | 1.5% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | all | 740 | 389 | 0 | 0.00% (0.98%) | 0 | 0.00% | 15.1% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 740 | 389 | 49 | 12.60% (16.26%) | 76 | 21.65% | 100.0% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 740 | 389 | 389 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 740 | 389 | 60 | 15.42% (19.35%) | 246 | 70.09% | 100.0% |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 740 | 389 | 0 | 0.00% (0.98%) | 0 | 0.00% | 0.0% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | original | 730 | 381 | 0 | 0.00% (1.00%) | 0 | 0.00% | 1.5% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 730 | 381 | 0 | 0.00% (1.00%) | 0 | 0.00% | 1.5% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | all | 730 | 381 | 0 | 0.00% (1.00%) | 0 | 0.00% | 15.3% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 730 | 381 | 56 | 14.70% (18.61%) | 74 | 21.20% | 100.0% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 730 | 381 | 381 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 730 | 381 | 60 | 15.75% (19.75%) | 244 | 69.91% | 100.0% |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 730 | 381 | 0 | 0.00% (1.00%) | 0 | 0.00% | 0.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | original | 740 | 419 | 0 | 0.00% (0.91%) | 0 | 0.00% | 3.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 740 | 419 | 0 | 0.00% (0.91%) | 0 | 0.00% | 3.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | all | 740 | 419 | 0 | 0.00% (0.91%) | 0 | 0.00% | 15.7% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 740 | 419 | 68 | 16.23% (20.06%) | 48 | 14.95% | 100.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 740 | 419 | 419 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 740 | 419 | 62 | 14.80% (18.52%) | 218 | 67.91% | 100.0% |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 740 | 419 | 0 | 0.00% (0.91%) | 0 | 0.00% | 0.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | original | 730 | 411 | 0 | 0.00% (0.93%) | 0 | 0.00% | 3.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 730 | 411 | 0 | 0.00% (0.93%) | 0 | 0.00% | 3.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | all | 730 | 411 | 0 | 0.00% (0.93%) | 0 | 0.00% | 15.9% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 730 | 411 | 74 | 18.00% (22.01%) | 47 | 14.73% | 100.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 730 | 411 | 411 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 730 | 411 | 62 | 15.09% (18.87%) | 216 | 67.71% | 100.0% |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 730 | 411 | 0 | 0.00% (0.93%) | 0 | 0.00% | 0.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | original | 740 | 375 | 0 | 0.00% (1.01%) | 0 | 0.00% | 3.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 740 | 375 | 0 | 0.00% (1.01%) | 0 | 0.00% | 3.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | all | 740 | 375 | 0 | 0.00% (1.01%) | 0 | 0.00% | 18.6% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 740 | 375 | 73 | 19.47% (23.78%) | 50 | 13.70% | 100.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 740 | 375 | 375 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 740 | 375 | 63 | 16.80% (20.92%) | 263 | 72.05% | 100.0% |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 740 | 375 | 0 | 0.00% (1.01%) | 0 | 0.00% | 0.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | original | 730 | 366 | 0 | 0.00% (1.04%) | 0 | 0.00% | 3.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 730 | 366 | 0 | 0.00% (1.04%) | 0 | 0.00% | 3.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | all | 730 | 366 | 0 | 0.00% (1.04%) | 0 | 0.00% | 18.9% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 730 | 366 | 82 | 22.40% (26.95%) | 49 | 13.46% | 100.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 730 | 366 | 366 | 100.00% (100.00%) | 0 | 0.00% | 100.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 730 | 366 | 63 | 17.21% (21.42%) | 262 | 71.98% | 100.0% |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 730 | 366 | 0 | 0.00% (1.04%) | 0 | 0.00% | 0.0% |

Per K: `results/pvldb/analysis/E14_confusion.csv`.

## E16 EXPLAIN-estimate guard with a tuned safety margin

execute if estimate × m ≤ K, block if estimate / m > K, else trial.  The *oracle-tuned* margin is the smallest m with no unsafe execution on that workload — chosen with the oracle's answers, so it is the best case for this baseline.

| workload | margin m | unsafe executions | unsafe share | false blocks | executed statically | deferred |
|---|---|---|---|---|---|---|
| imdb | 0.1 | 465 | 29.06% | 7.19% | 63.56% | 0.00% |
| imdb | 0.5 | 364 | 22.75% | 10.94% | 53.50% | 0.00% |
| imdb | 1 | 334 | 20.88% | 11.56% | 51.00% | 0.00% |
| imdb | 2 | 222 | 13.88% | 10.94% | 38.62% | 14.88% |
| imdb | 5 | 187 | 11.69% | 9.12% | 34.31% | 23.88% |
| imdb | 10 | 174 | 10.88% | 7.19% | 32.75% | 30.81% |
| imdb | 100 | 87 | 5.44% | 4.44% | 17.62% | 55.38% |
| imdb | 1000 | 33 | 2.06% | 4.38% | 7.06% | 70.81% |
| se-dba | 0.1 | 344 | 21.50% | 5.81% | 68.50% | 0.00% |
| se-dba | 0.5 | 212 | 13.25% | 6.88% | 59.19% | 0.00% |
| se-dba | 1 | 174 | 10.88% | 8.19% | 55.50% | 0.00% |
| se-dba | 2 | 77 | 4.81% | 6.88% | 44.81% | 14.37% |
| se-dba | 5 | 41 | 2.56% | 6.00% | 39.69% | 24.62% |
| se-dba | 10 | 28 | 1.75% | 5.81% | 36.25% | 32.25% |
| se-dba | 100 | 2 | 0.12% | 5.19% | 19.38% | 56.38% |
| se-dba | 1000 | 0 | 0.00% | 4.88% | 6.62% | 72.25% |
| se-superuser | 0.1 | 314 | 19.62% | 5.12% | 60.69% | 0.00% |
| se-superuser | 0.5 | 183 | 11.44% | 7.56% | 50.06% | 0.00% |
| se-superuser | 1 | 152 | 9.50% | 8.31% | 47.38% | 0.00% |
| se-superuser | 2 | 90 | 5.62% | 7.56% | 38.62% | 11.44% |
| se-superuser | 5 | 24 | 1.50% | 6.38% | 31.81% | 25.75% |
| se-superuser | 10 | 23 | 1.44% | 5.12% | 30.38% | 30.31% |
| se-superuser | 100 | 0 | 0.00% | 4.38% | 14.94% | 56.50% |
| se-superuser | 1000 | 0 | 0.00% | 4.06% | 5.94% | 70.06% |
| se-unix | 0.1 | 339 | 21.19% | 6.12% | 63.62% | 0.00% |
| se-unix | 0.5 | 241 | 15.06% | 8.56% | 55.06% | 0.00% |
| se-unix | 1 | 169 | 10.56% | 9.38% | 49.75% | 0.00% |
| se-unix | 2 | 92 | 5.75% | 8.56% | 40.50% | 14.56% |
| se-unix | 5 | 80 | 5.00% | 6.69% | 36.12% | 24.00% |
| se-unix | 10 | 25 | 1.56% | 6.12% | 31.75% | 31.87% |
| se-unix | 100 | 0 | 0.00% | 5.12% | 15.94% | 57.56% |
| se-unix | 1000 | 0 | 0.00% | 4.94% | 5.94% | 71.75% |

* imdb: oracle-tuned margin none of the margins is free of unsafe executions
* se-dba: oracle-tuned margin m = 1000: static execution 6.62%, false blocks 4.88%
* se-superuser: oracle-tuned margin m = 100: static execution 14.94%, false blocks 4.38%
* se-unix: oracle-tuned margin m = 100: static execution 15.94%, false blocks 5.12%

## E17 Bootstrap 95 % intervals (statements resampled, mean over K)

1000 resamples, seed 20261217.

| workload | source | guard | n | unsafe execute | false block | static execute |
|---|---|---|---|---|---|---|
| imdb | template | original | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.75% [2.69%, 4.94%] |
| imdb | template | fixed | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.75% [2.69%, 4.94%] |
| imdb | template | all | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 7.75% [6.12%, 9.62%] |
| imdb | template | all+probe | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 40.06% [36.06%, 44.75%] |
| imdb | template | baseline-pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 7.75% [6.12%, 9.62%] |
| imdb | template | all+pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 7.75% [6.12%, 9.62%] |
| imdb | template | baseline-explain | 320 | 20.88% [17.88%, 23.75%] | 11.56% [9.44%, 13.81%] | 51.00% [48.25%, 53.88%] |
| imdb | template | baseline-lint-where | 320 | 58.31% [53.69%, 62.44%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| imdb | template | baseline-lint-key | 320 | 21.56% [17.69%, 25.06%] | 32.00% [27.75%, 36.94%] | 31.25% [25.94%, 35.94%] |
| imdb | template | baseline-shadow-only | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-dba | template | original | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-dba | template | fixed | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-dba | template | all | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 13.81% [11.37%, 16.31%] |
| se-dba | template | all+probe | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 52.75% [49.19%, 56.31%] |
| se-dba | template | baseline-pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 10.50% [8.62%, 12.75%] |
| se-dba | template | all+pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 14.12% [11.81%, 16.69%] |
| se-dba | template | baseline-explain | 320 | 10.87% [9.38%, 12.38%] | 8.19% [6.50%, 10.06%] | 55.50% [52.88%, 58.06%] |
| se-dba | template | baseline-lint-where | 320 | 47.19% [43.62%, 50.75%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-dba | template | baseline-lint-key | 320 | 10.50% [8.38%, 12.69%] | 38.31% [34.31%, 42.69%] | 25.00% [20.00%, 29.69%] |
| se-dba | template | baseline-shadow-only | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-superuser | template | original | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-superuser | template | fixed | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-superuser | template | all | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 9.50% [7.62%, 11.69%] |
| se-superuser | template | all+probe | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 44.94% [40.69%, 49.25%] |
| se-superuser | template | baseline-pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 9.06% [7.25%, 11.06%] |
| se-superuser | template | all+pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 10.12% [8.12%, 12.38%] |
| se-superuser | template | baseline-explain | 320 | 9.50% [8.00%, 10.87%] | 8.31% [6.62%, 10.12%] | 47.38% [44.25%, 50.50%] |
| se-superuser | template | baseline-lint-where | 320 | 53.81% [49.62%, 57.75%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-superuser | template | baseline-lint-key | 320 | 10.50% [8.31%, 12.81%] | 31.69% [27.69%, 36.00%] | 25.00% [20.00%, 29.69%] |
| se-superuser | template | baseline-shadow-only | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-unix | template | original | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-unix | template | fixed | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.50% [1.50%, 3.62%] |
| se-unix | template | all | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 10.69% [8.69%, 13.00%] |
| se-unix | template | all+probe | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 48.06% [43.94%, 52.31%] |
| se-unix | template | baseline-pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 9.38% [7.56%, 11.44%] |
| se-unix | template | all+pessbound | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 11.00% [8.94%, 13.31%] |
| se-unix | template | baseline-explain | 320 | 10.56% [9.12%, 12.00%] | 9.38% [7.44%, 11.31%] | 49.75% [46.88%, 52.56%] |
| se-unix | template | baseline-lint-where | 320 | 51.44% [47.38%, 55.44%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-unix | template | baseline-lint-key | 320 | 10.62% [8.44%, 12.88%] | 34.19% [29.94%, 38.69%] | 25.00% [20.00%, 29.69%] |
| se-unix | template | baseline-shadow-only | 320 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | original | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 1.49% [0.68%, 2.30%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 1.49% [0.68%, 2.30%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | all | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 7.70% [5.54%, 9.86%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 148 | 6.62% [4.86%, 8.51%] | 10.27% [7.16%, 14.05%] | 43.78% [39.19%, 48.24%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 148 | 52.57% [47.43%, 57.70%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 148 | 8.11% [5.27%, 10.81%] | 33.24% [27.97%, 39.05%] | 22.30% [14.86%, 29.05%] |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | original | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 1.51% [0.68%, 2.47%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 1.51% [0.68%, 2.47%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | all | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 7.81% [5.75%, 10.00%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 146 | 7.67% [5.89%, 9.73%] | 10.14% [6.85%, 13.70%] | 45.34% [40.96%, 49.59%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 146 | 52.19% [47.12%, 57.12%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 146 | 8.22% [5.75%, 10.96%] | 33.42% [27.53%, 39.18%] | 22.60% [16.44%, 29.45%] |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | original | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.97% [1.35%, 4.59%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.97% [1.35%, 4.59%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | all | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 8.65% [6.62%, 10.81%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 148 | 9.19% [7.16%, 11.22%] | 6.49% [3.92%, 9.46%] | 46.08% [41.49%, 50.41%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 148 | 56.62% [52.03%, 61.62%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 148 | 8.38% [5.81%, 11.08%] | 29.46% [24.59%, 34.46%] | 22.30% [15.54%, 29.05%] |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | original | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.01% [1.37%, 4.66%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.01% [1.37%, 4.66%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | all | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 8.77% [6.58%, 10.68%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 146 | 10.14% [8.22%, 12.19%] | 6.44% [3.97%, 8.90%] | 47.40% [43.42%, 51.37%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 146 | 56.30% [51.51%, 61.10%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 146 | 8.49% [5.89%, 11.37%] | 29.59% [24.52%, 34.66%] | 22.60% [15.75%, 29.45%] |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | original | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.97% [1.35%, 4.59%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | fixed | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 2.97% [1.35%, 4.59%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | all | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 11.89% [9.19%, 14.73%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 148 | 9.86% [7.97%, 12.03%] | 6.76% [4.19%, 9.86%] | 52.43% [48.65%, 56.08%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-where | 148 | 50.68% [45.95%, 55.41%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-lint-key | 148 | 8.51% [5.81%, 11.49%] | 35.54% [30.54%, 41.08%] | 22.30% [15.54%, 29.73%] |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-shadow-only | 148 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | original | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.01% [1.37%, 4.66%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | fixed | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 3.01% [1.37%, 4.66%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | all | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 12.05% [9.18%, 14.79%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 146 | 11.23% [9.04%, 13.56%] | 6.71% [4.11%, 9.32%] | 54.38% [50.68%, 57.81%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-where | 146 | 50.14% [45.89%, 54.79%] | 0.00% [0.00%, 0.00%] | 100.00% [100.00%, 100.00%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-lint-key | 146 | 8.63% [5.89%, 11.37%] | 35.89% [30.68%, 41.10%] | 22.60% [15.75%, 29.45%] |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-shadow-only | 146 | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] | 0.00% [0.00%, 0.00%] |

## E12 Verification cost per statement (static decision, ms)

| workload | source | guard | median | p95 | p99 | n |
|---|---|---|---|---|---|---|
| imdb | template | original | 1.52 | 10.1 | 15.5 | 320 |
| imdb | template | all | 6.73 | 34.9 | 44.6 | 320 |
| imdb | template | all+probe | 24.6 | 113 | 500 | 320 |
| imdb | template | baseline-pessbound | 2.84 | 8.04 | 14.1 | 320 |
| imdb | template | baseline-explain | 1.39 | 14 | 18.3 | 320 |
| se-dba | template | original | 1.86 | 10.1 | 12.6 | 320 |
| se-dba | template | all | 11.6 | 28.9 | 37.6 | 320 |
| se-dba | template | all+probe | 22.2 | 75.8 | 98.6 | 320 |
| se-dba | template | baseline-pessbound | 3.01 | 10.1 | 15.1 | 320 |
| se-dba | template | baseline-explain | 1.29 | 2.47 | 3.91 | 320 |
| se-superuser | template | original | 2.26 | 9.33 | 12.1 | 320 |
| se-superuser | template | all | 12.9 | 30.2 | 37 | 320 |
| se-superuser | template | all+probe | 28.9 | 173 | 229 | 320 |
| se-superuser | template | baseline-pessbound | 2.59 | 7.1 | 14.8 | 320 |
| se-superuser | template | baseline-explain | 1.42 | 13.9 | 16.5 | 320 |
| se-unix | template | original | 2.34 | 9.77 | 12 | 320 |
| se-unix | template | all | 12.3 | 30.3 | 37.1 | 320 |
| se-unix | template | all+probe | 26.2 | 112 | 146 | 320 |
| se-unix | template | baseline-pessbound | 2.61 | 6.16 | 15.5 | 320 |
| se-unix | template | baseline-explain | 1.37 | 14 | 15.8 | 320 |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | original | 1.71 | 9.22 | 15.2 | 159 |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | all | 7.35 | 30.1 | 37.9 | 159 |
| se-superuser | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 1.51 | 13.8 | 16.2 | 159 |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | original | 1.62 | 11 | 16.8 | 157 |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | all | 7.04 | 31.4 | 42.3 | 157 |
| se-superuser | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 1.52 | 13.6 | 14.3 | 157 |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | original | 1.38 | 8.44 | 11.1 | 159 |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | all | 6.74 | 26.3 | 31.2 | 159 |
| se-unix | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 1.67 | 4.4 | 17.8 | 159 |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | original | 1.3 | 9.31 | 12 | 157 |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | all | 8 | 26.9 | 29.6 | 157 |
| se-unix | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 1.66 | 14.4 | 15.4 | 157 |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | original | 2.52 | 10.4 | 11.4 | 159 |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | all | 7.93 | 30.4 | 32.6 | 159 |
| stackexchange | qwen2.5-coder-14b-instruct-q4_k_m | baseline-explain | 2.11 | 3.28 | 3.54 | 159 |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | original | 1.77 | 9.31 | 13.7 | 157 |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | all | 7.98 | 28 | 33.9 | 157 |
| stackexchange | qwen2.5-coder-32b-instruct-q4_k_m | baseline-explain | 1.81 | 2.85 | 3.81 | 157 |

## E12 Resources per notebook step

| step | exit | wall s | harness CPU s | harness peak RSS MiB | PostgreSQL peak MiB | PostgreSQL mean CPU % | DB growth MiB |
|---|---|---|---|---|---|---|---|
| aci-ablation | 0 | 82 | 27 | 327.7 | 11274.2 | 107.1 | 0.0 |
| aci-report | 0 | 2 | 0 | 7.5 | 11192.3 | 3.5 | 0.0 |
| aci-report | 0 | 2 | 0 | 6.2 | 11089.9 | 3.6 | 0.0 |
| aci-report | 0 | 2 | 0 | 6.2 | 11315.2 | 3.5 | 0.0 |
| aci-soundness-tests | 0 | 211 | 21 | 110.4 | 11407.4 | 82.3 | 0.0 |
| aci-stability | 0 | 458 | 124 | 338.9 | 11714.6 | 107.6 | 0.0 |
| aci-stability | 0 | 418 | 88 | 341.1 | 11786.2 | 110.8 | 0.0 |
| aci-v2 | 0 | 80 | 24 | 297.4 | 11499.5 | 89.0 | 0.0 |
| aci-v2 | 0 | 68 | 22 | 320.7 | 11233.3 | 89.2 | 0.0 |
| collect | 0 | 13 | 5 | 34.0 | 10260.5 | 1.9 | 0.0 |
| count-probe | 0 | 41 | 10 | 278.0 | 11345.9 | 66.2 | 0.0 |
| dataset-stats | 0 | 28 | 1 | 89.6 | 8421.4 | 82.0 | 0.0 |
| dataset-stats | 0 | 30 | 1 | 89.4 | 8342.5 | 41.0 | 0.0 |
| docker-crash | 0 | 3 | 0 | 47.8 | 10342.4 | 6.6 | 0.0 |
| docker-crash | 0 | 1 | 0 | 12.8 | 10874.9 | 0.0 | 0.0 |
| docker-research | 0 | 5 | 0 | 49.3 | None | None | None |
| docker-research | 0 | 2 | 0 | 12.9 | 608.6 | 0.3 | 0.0 |
| docker-research | 0 | 2 | 0 | 16.9 | 4261.9 | 3.4 | 0.0 |
| docker-research | 0 | 2 | 0 | 12.8 | 4193.3 | 0.0 | 0.0 |
| docker-test | 0 | 3 | 0 | 48.1 | 629.8 | 48.6 | 0.0 |
| docker-test | 0 | 2 | 0 | 9.6 | 608.7 | 3.6 | 0.0 |
| docker-test | 0 | 2 | 0 | 12.9 | 4262.9 | 3.3 | 0.0 |
| docker-test | 0 | 2 | 0 | 12.8 | 4193.3 | 4.9 | 0.0 |
| E1-E5-synthetic-correctness | 0 | 286 | 86 | 429.0 | 11120.6 | 108.4 | 30.1 |
| E13-orheavy | 0 | 542 | 77 | 121.6 | 11397.1 | 128.1 | 334.1 |
| E14-transactions | 0 | 2144 | 33 | 121.8 | 11294.7 | 230.8 | -48.1 |
| E15-stress-failures-crash | 0 | 919 | 475 | 176.9 | 10885.1 | 60.4 | -0.0 |
| E16-structure | 0 | 317 | 168 | 137.8 | 10342.4 | 9.9 | 0.0 |
| E17-writemix | 0 | 803 | 46 | 102.7 | 11345.9 | 171.2 | -89.8 |
| E2-precision | 0 | 10 | 9 | 433.1 | 10977.3 | 0.1 | 0.0 |
| E20-contention-realdata | 0 | 500 | 101 | 252.8 | 11161.6 | 144.8 | 1957.8 |
| E20-contention-realdata | 0 | 4 | 3 | 272.7 | 11315.2 | 5.3 | 0.0 |
| E20-contention-report | 0 | 2 | 0 | 6.4 | 10260.5 | 3.5 | 0.0 |
| E20-contention-report | 0 | 2 | 0 | 6.4 | 11315.2 | 3.8 | 0.0 |
| E20-contention-synthetic | 0 | 419 | 287 | 159.9 | 10885.1 | 62.1 | 0.0 |
| E6-scalability | 0 | 424 | 9 | 125.3 | 11366.4 | 123.0 | 2526.6 |
| E7-concurrency | 0 | 32 | 12 | 96.0 | 10874.9 | 33.6 | 8.0 |
| endtoend-imdb | 0 | 2381 | 5 | 121.4 | 12288.0 | 222.9 | 0.2 |
| endtoend-report | 0 | 4 | 3 | 91.7 | 11284.5 | 3.6 | 0.0 |
| endtoend-se | 0 | 4162 | 3169 | 589.6 | 11550.7 | 251.8 | 4.8 |
| factorial-analysis | 0 | 61 | 53 | 571.2 | 11714.6 | 3.1 | 0.0 |
| factorial-imdb | 0 | 10024 | 237 | 646.8 | 12093.4 | 163.3 | 12.7 |
| factorial-se | 0 | 10578 | 1774 | 666.2 | 11581.4 | 146.2 | -467.3 |
| igbench-analysis | 0 | 2 | 0 | 6.5 | 10342.4 | 3.7 | 0.0 |
| igbench-strict | 0 | 20 | 11 | 74.4 | 10342.4 | 30.6 | 0.0 |
| igbench | 0 | 119 | 69 | 62.5 | 10342.4 | 23.2 | 0.0 |
| llm-check | 0 | 2 | 0 | 6.2 | 11407.4 | 0.0 | 0.0 |
| llm-check | 0 | 2159 | 141 | 184.4 | 11325.4 | 159.9 | -56.7 |
| main-realdata | 0 | 6089 | 191 | 269.4 | 11991.0 | 172.1 | -106.9 |
| pessimistic-bound | 0 | 446 | 7 | 282.9 | 11991.0 | 143.9 | 0.0 |
| pip-llama | 1 | 650 | 43 | 130.1 | 10132.5 | 1.7 | 0.0 |
| pvldb-analysis | 0 | 31 | 28 | 275.9 | 10260.5 | 3.4 | 0.0 |
| pytest-full | 1 | 619 | 217 | 156.5 | 9922.6 | 53.6 | 0.0 |
| report-realdata | 0 | 39 | 36 | 672.4 | 11407.4 | 2.6 | 0.0 |
| report-realdata | 0 | 36 | 33 | 672.4 | 11407.4 | 0.9 | 0.0 |
| report-realdata | 0 | 38 | 34 | 671.3 | 11714.6 | 0.9 | 0.0 |
| report-realdata | 0 | 37 | 33 | 670.3 | 10260.5 | 1.7 | 0.0 |
| report-research | 0 | 14 | 9 | 470.4 | 10260.5 | 1.6 | 0.0 |
| theorem-4.4-cascade | 0 | 3716 | 1818 | 76.4 | 9923.6 | 35.4 | 0.0 |
| theorem-4.7-locked-executor | 1 | 92 | 12 | 69.4 | 9918.5 | 32.7 | 0.0 |
| theorem-4.7-locked-executor | 0 | 99 | 12 | 71.6 | 4194.3 | 39.6 | 0.0 |
