use std::collections::{BTreeMap, BTreeSet, VecDeque};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Edge {
    pub from: String,
    pub relation: String,
    pub to: Option<String>,
    pub unresolved: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Closure {
    pub keys: Vec<String>,
    pub unresolved: Vec<String>,
}

pub fn closure(root: &str, edges: &[Edge]) -> Closure {
    let mut adj: BTreeMap<&str, Vec<&Edge>> = BTreeMap::new();
    for edge in edges {
        adj.entry(edge.from.as_str()).or_default().push(edge);
    }

    let mut visited: BTreeSet<String> = BTreeSet::new();
    let mut unresolved: BTreeSet<String> = BTreeSet::new();
    let mut queue: VecDeque<String> = VecDeque::new();

    visited.insert(root.to_string());
    queue.push_back(root.to_string());

    while let Some(curr) = queue.pop_front() {
        if let Some(outgoing) = adj.get(curr.as_str()) {
            for edge in outgoing {
                if let Some(ref missing) = edge.unresolved {
                    unresolved.insert(missing.clone());
                }
                if let Some(ref target) = edge.to {
                    if visited.insert(target.clone()) {
                        queue.push_back(target.clone());
                    }
                }
            }
        }
    }

    Closure {
        keys: visited.into_iter().collect(),
        unresolved: unresolved.into_iter().collect(),
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_cycle_and_unreachable() {
        let edges = vec![
            Edge {
                from: "a".into(),
                relation: "dep".into(),
                to: Some("b".into()),
                unresolved: None,
            },
            Edge {
                from: "b".into(),
                relation: "dep".into(),
                to: Some("c".into()),
                unresolved: None,
            },
            Edge {
                from: "c".into(),
                relation: "dep".into(),
                to: Some("a".into()),
                unresolved: None,
            },
            Edge {
                from: "x".into(),
                relation: "dep".into(),
                to: Some("y".into()),
                unresolved: Some("z".into()),
            },
        ];
        let res = closure("a", &edges);
        assert_eq!(res.keys, vec!["a", "b", "c"]);
        assert!(res.unresolved.is_empty());
    }

    #[test]
    fn test_missing_refs_and_sorting() {
        let edges = vec![
            Edge {
                from: "root".into(),
                relation: "r1".into(),
                to: Some("beta".into()),
                unresolved: Some("miss_b".into()),
            },
            Edge {
                from: "beta".into(),
                relation: "r2".into(),
                to: Some("alpha".into()),
                unresolved: Some("miss_a".into()),
            },
            Edge {
                from: "alpha".into(),
                relation: "r3".into(),
                to: None,
                unresolved: Some("miss_b".into()),
            },
        ];
        let res = closure("root", &edges);
        assert_eq!(res.keys, vec!["alpha", "beta", "root"]);
        assert_eq!(res.unresolved, vec!["miss_a", "miss_b"]);
    }
}
