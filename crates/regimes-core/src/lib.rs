//! Shared contracts and research calculations for Regimes.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Observation {
    /// ISO 8601 date at which the observation applies.
    pub effective: String,
    /// First date this value was available to the researcher.
    pub available: Option<String>,
    pub value: f64,
}

impl Observation {
    /// Unknown availability cannot be used in predictive validation.
    pub fn known_at(&self, decision_date: &str) -> bool {
        valid_date(decision_date)
            && valid_date(&self.effective)
            && self.effective.as_str() <= decision_date
            && self
                .available
                .as_deref()
                .is_some_and(|d| valid_date(d) && d <= decision_date)
            && self.value.is_finite()
    }
}

fn valid_date(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() == 10
        && b[4] == b'-'
        && b[7] == b'-'
        && b.iter()
            .enumerate()
            .all(|(i, c)| i == 4 || i == 7 || c.is_ascii_digit())
        && s[5..7].parse::<u32>().is_ok_and(|m| (1..=12).contains(&m))
        && s[8..10].parse::<u32>().is_ok_and(|d| (1..=31).contains(&d))
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Cluster {
    pub id: String,
    pub expected_excess: Option<f64>,
    pub probability_outperform: Option<f64>,
    pub uncertainty: f64,
    pub in_sample: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AllocationRequest {
    pub budget: f64,
    pub default_cap: f64,
    #[serde(default)]
    pub overrides: std::collections::BTreeMap<String, f64>,
    pub min_probability: f64,
    pub min_excess: f64,
    pub clusters: Vec<Cluster>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Allocation {
    pub id: String,
    pub dollars: f64,
    pub reason: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Portfolio {
    pub allocations: Vec<Allocation>,
    pub cash: f64,
}

/// Conservative deterministic sizing. Uncertainty is a nonnegative penalty
/// expressed in return units. This is a heuristic, not an optimizer.
pub fn allocate(r: &AllocationRequest) -> Result<Portfolio, String> {
    if !r.budget.is_finite()
        || r.budget < 0.0
        || !r.default_cap.is_finite()
        || r.default_cap < 0.0
        || !r.min_probability.is_finite()
        || !(0.0..=1.0).contains(&r.min_probability)
        || !r.min_excess.is_finite()
        || r.overrides.values().any(|v| !v.is_finite() || *v < 0.0)
    {
        return Err("Invalid budget, cap or qualification threshold".into());
    }
    let mut ids = std::collections::BTreeSet::new();
    for c in &r.clusters {
        if !ids.insert(&c.id)
            || c.id.is_empty()
            || !c.uncertainty.is_finite()
            || c.uncertainty < 0.0
            || c.expected_excess.is_some_and(|v| !v.is_finite())
            || c.probability_outperform
                .is_some_and(|v| !v.is_finite() || !(0.0..=1.0).contains(&v))
        {
            return Err("Cluster IDs must be unique and metrics finite and valid".into());
        }
    }
    let mut cash = r.budget;
    let mut allocations = Vec::new();
    for c in &r.clusters {
        let cap = *r.overrides.get(&c.id).unwrap_or(&r.default_cap);
        let (dollars, reason) = match (c.expected_excess, c.probability_outperform) {
            (Some(e), Some(p)) if e >= r.min_excess && p >= r.min_probability => {
                let penalty = c.uncertainty + if c.in_sample { 0.01 } else { 0.0 };
                let fraction = if e > 0.0 {
                    (1.0 - penalty / e).clamp(0.0, 1.0)
                } else {
                    0.0
                };
                (
                    (cap * fraction).min(cash),
                    "Qualified; cap reduced for uncertainty",
                )
            }
            (Some(_), Some(_)) => (0.0, "Below qualification thresholds"),
            _ => (0.0, "Required metric unavailable"),
        };
        cash = (cash - dollars).max(0.0);
        allocations.push(Allocation {
            id: c.id.clone(),
            dollars,
            reason: reason.into(),
        });
    }
    Ok(Portfolio { allocations, cash })
}

/// Sample covariance on aligned observations using the Statsaas numerical library.
pub fn covariance(x: &[f64], y: &[f64]) -> Result<f64, String> {
    if x.iter().chain(y).any(|v| !v.is_finite()) {
        return Err("Observations must be finite".into());
    }
    numkit::stats::covariance(x, y, 1).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn historical_availability() {
        let mut o = Observation {
            effective: "2020-01-01".into(),
            available: None,
            value: 1.0,
        };
        assert!(!o.known_at("2020-02-01"));
        o.available = Some("2020-03-01".into());
        assert!(!o.known_at("2020-02-01"));
        assert!(o.known_at("2020-03-01"));
    }
    #[test]
    fn covariance_uses_sample_divisor() {
        assert_eq!(covariance(&[1., 2., 3.], &[2., 4., 6.]).unwrap(), 2.);
        assert!(covariance(&[1.], &[2.]).is_err());
    }
    #[test]
    fn allocation_obeys_caps_missing_and_budget() {
        let r = AllocationRequest {
            budget: 600.,
            default_cap: 500.,
            overrides: [("a".into(), 800.)].into(),
            min_probability: 0.6,
            min_excess: 0.01,
            clusters: vec![
                Cluster {
                    id: "a".into(),
                    expected_excess: Some(0.1),
                    probability_outperform: Some(0.8),
                    uncertainty: 0.02,
                    in_sample: false,
                },
                Cluster {
                    id: "b".into(),
                    expected_excess: None,
                    probability_outperform: Some(0.8),
                    uncertainty: 0.,
                    in_sample: false,
                },
            ],
        };
        let p = allocate(&r).unwrap();
        assert_eq!(p.allocations[0].dollars, 600.);
        assert_eq!(p.allocations[1].dollars, 0.);
        assert_eq!(p.cash, 0.);
    }
}

/// Compare exposure vectors in the metric induced by parameter covariance.
/// Singular covariance is allowed, but zero norm exposures are undefined.
pub fn exposure_geometry(
    exposures: &[Vec<f64>],
    covariance: &[Vec<f64>],
    tolerance: f64,
) -> Result<Geometry, String> {
    use nalgebra::{DMatrix, DVector, SymmetricEigen};
    let n = covariance.len();
    if n == 0
        || n > 512
        || exposures.is_empty()
        || exposures.len() > 512
        || !tolerance.is_finite()
        || !(0.0..=1.0).contains(&tolerance)
        || covariance
            .iter()
            .any(|r| r.len() != n || r.iter().any(|x| !x.is_finite()))
        || exposures
            .iter()
            .any(|r| r.len() != n || r.iter().any(|x| !x.is_finite()))
    {
        return Err("Provide finite, aligned exposures and a square covariance matrix".into());
    }
    let m = DMatrix::from_fn(n, n, |i, j| covariance[i][j]);
    let scale = m.iter().fold(1.0_f64, |a, b| a.max(b.abs()));
    if (&m - m.transpose()).amax() > 1e-12 * scale {
        return Err("Covariance must be symmetric".into());
    }
    let eigen = SymmetricEigen::new((&m + m.transpose()) * 0.5).eigenvalues;
    let cutoff = 1e-10 * eigen.amax().max(1e-15);
    if eigen.iter().any(|x| *x < -cutoff) {
        return Err("Covariance must be positive semidefinite".into());
    }
    let vectors: Vec<_> = exposures
        .iter()
        .map(|v| DVector::from_column_slice(v))
        .collect();
    let norms: Vec<_> = vectors
        .iter()
        .map(|v| (v.transpose() * &m * v)[(0, 0)].max(0.0).sqrt())
        .collect();
    let mut pairs = Vec::new();
    for i in 0..vectors.len() {
        for j in i + 1..vectors.len() {
            let similarity = if norms[i] * norms[j] > 1e-15 {
                Some(
                    ((vectors[i].transpose() * &m * &vectors[j])[(0, 0)] / (norms[i] * norms[j]))
                        .clamp(-1.0, 1.0),
                )
            } else {
                None
            };
            pairs.push(ExposurePair {
                first: i,
                second: j,
                similarity,
                orthogonal: similarity.is_some_and(|v| v.abs() <= tolerance),
            });
        }
    }
    Ok(Geometry {
        effective_rank: eigen.iter().filter(|x| **x > cutoff).count(),
        cutoff,
        pairs,
    })
}

#[derive(Debug, Serialize, Deserialize)]
pub struct Geometry {
    pub effective_rank: usize,
    pub cutoff: f64,
    pub pairs: Vec<ExposurePair>,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct ExposurePair {
    pub first: usize,
    pub second: usize,
    pub similarity: Option<f64>,
    pub orthogonal: bool,
}

#[cfg(test)]
mod geometry_tests {
    use super::*;
    #[test]
    fn redundant_dimensions_and_zero_norm() {
        let g = exposure_geometry(
            &[vec![1., 0.], vec![0., 1.]],
            &[vec![1., 1.], vec![1., 1.]],
            0.01,
        )
        .unwrap();
        assert_eq!(g.effective_rank, 1);
        assert!(!g.pairs[0].orthogonal);
        let g = exposure_geometry(
            &[vec![1., 0.], vec![0., 1.]],
            &[vec![1., 0.], vec![0., 1.]],
            0.01,
        )
        .unwrap();
        assert!(g.pairs[0].orthogonal);
        assert!(
            exposure_geometry(
                &[vec![1., 0.], vec![0., 1.]],
                &[vec![1., 2.], vec![2., 1.]],
                0.01
            )
            .is_err()
        );
    }
}

/// One completed holding period. Returns include the same dates for asset and benchmark.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Episode {
    pub start: String,
    pub end: String,
    pub available: Option<String>,
    pub conditions: std::collections::BTreeMap<String, String>,
    pub asset_return: f64,
    pub benchmark_return: f64,
}

#[derive(Debug, Serialize, Deserialize)]
pub struct HistoricalResult {
    pub count: usize,
    pub mean_excess: Option<f64>,
    pub fraction_outperforming: Option<f64>,
    pub excluded: usize,
    pub interpretation: String,
}

/// Descriptive equal-weight episode comparison. This is not an out-of-sample forecast.
pub fn historical_filter(
    episodes: &[Episode],
    conditions: &std::collections::BTreeMap<String, String>,
    decision_date: &str,
) -> Result<HistoricalResult, String> {
    if !valid_date(decision_date) {
        return Err("decision_date must be an ISO date".into());
    }
    let mut excess = Vec::new();
    for e in episodes {
        if !valid_date(&e.start)
            || !valid_date(&e.end)
            || e.start > e.end
            || !e.asset_return.is_finite()
            || !e.benchmark_return.is_finite()
        {
            return Err("Invalid episode dates or returns".into());
        }
        if e.end.as_str() <= decision_date
            && e.available
                .as_deref()
                .is_some_and(|d| valid_date(d) && d <= decision_date)
            && conditions
                .iter()
                .all(|(k, v)| e.conditions.get(k) == Some(v))
        {
            excess.push(e.asset_return - e.benchmark_return);
        }
    }
    let n = excess.len();
    Ok(HistoricalResult {
        count:n, mean_excess: (n > 0).then(|| excess.iter().sum::<f64>() / n as f64),
        fraction_outperforming: (n > 0).then(|| excess.iter().filter(|v| **v > 0.).count() as f64 / n as f64),
        excluded:episodes.len()-n,
        interpretation:"Descriptive equal-weight historical episodes. Selection bias and dependence may affect results.".into(),
    })
}

/// Adjust a family of p-values using the Statsaas Holm procedure.
pub fn holm_adjust(p: &[f64]) -> Result<Vec<f64>, String> {
    hypotest::multiple::holm(p).map_err(|e| e.to_string())
}

/// Content-addressed immutable records in a caller-provided workspace directory.
/// The caller must enforce ownership before selecting the directory.
pub fn save_record(root: &std::path::Path, record: &serde_json::Value) -> Result<String, String> {
    use sha2::{Digest, Sha256};
    use std::io::Write;
    let bytes = serde_json::to_vec(record).map_err(|e| e.to_string())?;
    let id = Sha256::digest(&bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect::<String>();
    std::fs::create_dir_all(root).map_err(|e| e.to_string())?;
    let dest = root.join(format!("{id}.json"));
    // Publish atomically after writing the complete record.
    let temp = root.join(format!(".{id}.{}.tmp", std::process::id()));
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)
        .map_err(|e| e.to_string())?;
    let result = (|| -> std::io::Result<()> {
        file.write_all(&bytes)?;
        file.sync_all()?;
        std::fs::rename(&temp, &dest)?;
        std::fs::File::open(root)?.sync_all()
    })();
    if result.is_err() {
        let _ = std::fs::remove_file(&temp);
    }
    result.map_err(|e| e.to_string())?;
    Ok(id)
}

pub fn load_record(root: &std::path::Path, id: &str) -> Result<serde_json::Value, String> {
    use sha2::{Digest, Sha256};
    if id.len() != 64 || !id.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("Invalid record ID".into());
    }
    let bytes = std::fs::read(root.join(format!("{id}.json"))).map_err(|e| e.to_string())?;
    if Sha256::digest(&bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect::<String>()
        != id
    {
        return Err("Record checksum mismatch".into());
    }
    serde_json::from_slice(&bytes).map_err(|e| e.to_string())
}

#[cfg(test)]
mod history_tests {
    use super::*;
    #[test]
    fn future_and_unknown_data_are_excluded() {
        let e = Episode {
            start: "2019-01-01".into(),
            end: "2020-01-01".into(),
            available: Some("2020-02-01".into()),
            conditions: Default::default(),
            asset_return: 0.12,
            benchmark_return: 0.08,
        };
        let mut unknown = e.clone();
        unknown.available = None;
        let r = historical_filter(&[e, unknown], &Default::default(), "2020-01-15").unwrap();
        assert_eq!(r.count, 0);
        assert_eq!(r.mean_excess, None);
    }
    #[test]
    fn holm_is_monotone() {
        assert_eq!(holm_adjust(&[0.01, 0.04]).unwrap(), vec![0.02, 0.04]);
    }
}

#[derive(Debug, Serialize)]
pub struct ConditionalFit {
    pub intercept: f64,
    pub coefficients: Vec<f64>,
    pub predicted_excess: f64,
    pub residual_std: f64,
    pub observations: usize,
}

/// Ordinary least squares on aligned, historically eligible rows.
/// The caller is responsible for chronological splitting and feature availability.
pub fn conditional_fit(
    features: &[Vec<f64>],
    excess: &[f64],
    scenario: &[f64],
) -> Result<ConditionalFit, String> {
    use nalgebra::{DMatrix, DVector};
    let n = features.len();
    let k = scenario.len();
    if k == 0
        || k > 128
        || n <= k + 1
        || n > 100_000
        || excess.len() != n
        || features
            .iter()
            .any(|r| r.len() != k || r.iter().any(|v| !v.is_finite()))
        || excess.iter().chain(scenario).any(|v| !v.is_finite())
    {
        return Err("Provide aligned finite rows with more observations than coefficients".into());
    }
    let x = DMatrix::from_fn(
        n,
        k + 1,
        |i, j| if j == 0 { 1. } else { features[i][j - 1] },
    );
    let y = DVector::from_column_slice(excess);
    let svd = x.clone().svd(true, true);
    let cutoff = svd.singular_values.amax() * (n.max(k + 1) as f64) * f64::EPSILON;
    if svd.singular_values.iter().any(|v| *v <= cutoff) {
        return Err("Redundant parameters prevent a unique fit; remove dependent columns".into());
    }
    let beta = svd.solve(&y, cutoff).map_err(|e| e.to_string())?;
    let residual = y - x * &beta;
    let predicted_excess = beta[0]
        + scenario
            .iter()
            .enumerate()
            .map(|(i, v)| v * beta[i + 1])
            .sum::<f64>();
    Ok(ConditionalFit {
        intercept: beta[0],
        coefficients: beta.iter().skip(1).copied().collect(),
        predicted_excess,
        residual_std: (residual.norm_squared() / (n - k - 1) as f64).sqrt(),
        observations: n,
    })
}

#[cfg(test)]
mod conditional_tests {
    use super::*;
    #[test]
    fn linear_fit_and_redundancy() {
        let fit = conditional_fit(
            &[vec![0.], vec![1.], vec![2.], vec![3.]],
            &[1., 3., 5., 7.],
            &[4.],
        )
        .unwrap();
        assert!((fit.predicted_excess - 9.).abs() < 1e-10);
        assert!(
            conditional_fit(
                &[vec![1., 1.], vec![2., 2.], vec![3., 3.], vec![4., 4.]],
                &[1., 2., 3., 4.],
                &[1., 1.]
            )
            .is_err()
        );
    }
}
