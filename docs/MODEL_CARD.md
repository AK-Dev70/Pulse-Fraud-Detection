# Model card · PulseTree

## Data provenance

The European credit card fraud benchmark is credited to the Machine Learning Group at Université Libre de Bruxelles and collaborators. See the [dataset page](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud) and the [TensorFlow example](https://www.tensorflow.org/tutorials/structured_data/imbalanced_data). The training command downloads the [CSV mirror](https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv) and checks SHA-256 against the constant in [train.py](../pulse/train.py). Users should review the source terms before reuse. The raw dataset is excluded from the archives.

The observed source has 284,807 transactions and 492 positive labels. The first exact match on Time, Amount and V1–V28 is retained when input vectors repeat. This removes 1,081 records including 19 positive labels. The target is never used for deduplication. Identical vectors might represent legitimate repetitions. The retained data may still contain near-duplicates.

## Features and training

- Input contains elapsed seconds, a nonnegative amount, and 28 anonymous numeric components. Elapsed time is converted to a sine and cosine with an 86,400-second period. This is a relative phase. There is no known local timestamp.
- Amount becomes log(1 + amount) and a zero indicator. The dashboard uses EUR for display as a demo assumption. The CSV has no currency column. There is no exchange rate conversion.
- The same 32-feature transformation is used in the API, Kafka and training. No card IDs, merchant IDs or identity data are available. V1–V28 are supplied transformations whose original meanings and preprocessing are unavailable. The application cannot derive them from ordinary bank statements.
- Seed 71 and chronological boundaries are recorded in the source and metrics. The references use balanced logistic regression with training-only scaling and a balanced-subsample random forest. Class weights, depth and tree complexity vary across the boosted candidates. The six boosted settings constitute a small fixed tuning grid.
- The best eligible validation AP was 0.7244. The third period supplies both calibration data and the F1 operating point. There are only 33 fraud labels there. Treat the score as an experimental risk estimate. The displayed percentage is not a guarantee of a real-world probability.
- The holdout is used for reporting and post-training quality checks. Repeatedly optimizing against the dashboard would contaminate its status as a holdout. Use a new, later test period if tuning further.

## Explaining a score

The booster produces raw margin m. A sigmoid applied to a × m + b calibrates the output. Each native TreeSHAP contribution is multiplied by a. The intercept b is added to the adjusted baseline. Together those terms reproduce the calibrated log-odds. Positive terms push the score higher, and negative terms lower it. The dashboard displays the six strongest terms by absolute value. The API returns all 32 terms. An external SHAP check on 64 test examples produced zero maximum absolute difference for feature contributions.

Feature explanations describe the model's computation. They do not establish cause or provide enough evidence to accuse a person of fraud.

## Simulation and monitoring

The synthetic library uses multivariate normal draws from training class means and covariances in transformed amount space, with simulated elapsed seconds and clipped amounts. Its 600 entries are generated vectors. The stream oversamples unusual cases and the stress action selects a fixed high-scoring example. Repeated stress clicks use new IDs. Never present the simulated flag rate as fraud prevalence or manually reviewed demo outcomes as model accuracy.

The dashboard compares feature histograms against fixed training quantiles with smoothing of 0.5 per bucket. Live drift uses up to 1,000 events of the active version, with a 100-row minimum. The PSI threshold of 0.20 is a demonstration setting. Large changes in time phase can result from the way the periods were split. The separate Evidently PSI report flagged 7 of 32 features at its threshold. Differences in binning can change the results. Investigate drift and label quality before considering a retrain.

## Responsible scope

This short historical benchmark does not cover modern fraud patterns, business costs, fairness across demographic groups, adversarial inputs or delayed outcomes. Additional validation would require later representative data, secure ingestion, monitored human decisions and operational policies. This app is for education and portfolio review with synthetic requests.
