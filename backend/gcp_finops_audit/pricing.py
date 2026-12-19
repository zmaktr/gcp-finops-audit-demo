"""Illustrative GCP list prices (USD, us-central1 / US multi-region, on-demand).

These are reference values used to generate the synthetic dataset and to estimate
savings. They approximate public list prices at the time of writing and are NOT
authoritative — always verify against https://cloud.google.com/pricing before
using numbers in a real engagement.
"""

HOURS_PER_MONTH = 730  # Google's billing convention for monthly estimates
SECONDS_PER_DAY = 86_400

# Compute Engine (per vCPU-hour / per GiB-hour)
N2_CORE_HOUR = 0.031611
N2_RAM_GIB_HOUR = 0.004237
E2_CORE_HOUR = 0.021811
E2_RAM_GIB_HOUR = 0.002923
N2_SUSTAINED_USE_DISCOUNT = 0.20  # effective SUD for an N2 VM running the full month

# Persistent Disk / snapshots (per GiB-month)
PD_STANDARD_GIB_MONTH = 0.04
PD_BALANCED_GIB_MONTH = 0.10
PD_SSD_GIB_MONTH = 0.17
SNAPSHOT_GIB_MONTH = 0.05

# GKE
GKE_CLUSTER_FEE_HOUR = 0.10
SPOT_DISCOUNT_ASSUMED = 0.60  # conservative; Spot VMs are typically 60-91% off

# Cloud Run
CR_REQ_CPU_VCPU_SEC = 0.000024       # request-based billing
CR_REQ_MEM_GIB_SEC = 0.0000025
CR_INST_CPU_VCPU_SEC = 0.000018      # instance-based billing (CPU always allocated)
CR_INST_MEM_GIB_SEC = 0.000002
CR_REQUESTS_PER_MILLION = 0.40

# Cloud SQL (per vCPU-hour / per GiB-hour; HA = 2x), SSD storage per GiB-month
SQL_VCPU_HOUR = 0.0413
SQL_RAM_GIB_HOUR = 0.0070
SQL_SSD_GIB_MONTH = 0.17

# BigQuery
BQ_ON_DEMAND_TIB = 6.25
BQ_ACTIVE_STORAGE_GIB_MONTH = 0.02
BQ_LONG_TERM_STORAGE_GIB_MONTH = 0.01
BQ_STANDARD_SLOT_HOUR = 0.04
BQ_AUTOSCALE_OVERHEAD = 1.25  # autoscaler scales in 50-slot steps with 1-min minimums

# Cloud Storage / Networking
GCS_STANDARD_GIB_MONTH = 0.020
GCS_NEARLINE_GIB_MONTH = 0.010
EGRESS_INTERNET_GIB = 0.12
EGRESS_INTER_ZONE_GIB = 0.01
NAT_GATEWAY_HOUR = 0.0044 * 20  # ~20 VM-equivalents behind NAT
NAT_DATA_GIB = 0.045
LB_FORWARDING_RULE_HOUR = 0.025
