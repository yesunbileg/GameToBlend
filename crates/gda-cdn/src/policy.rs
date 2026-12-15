use anyhow::{anyhow, Result};
use url::{Host, Url};

fn normalize_allowed_host(input: &str) -> Option<String> {
    if input.is_empty()
        || input.contains(':')
        || input
            .chars()
            .any(|c| c.is_control() || matches!(c, '/' | '@' | '?' | '#' | '\\'))
    {
        return None;
    }
    let url = Url::parse(&format!("https://{input}/")).ok()?;
    if !matches!(url.host(), Some(Host::Domain(_)))
        || url.port().is_some()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.path() != "/"
        || url.query().is_some()
        || url.fragment().is_some()
    {
        return None;
    }
    Some(url.host_str()?.trim_end_matches('.').to_owned())
}

pub fn validate(input: &str, allowed: &[String]) -> Result<Url> {
    if input.chars().any(|c| c.is_control() || c == '\\') {
        return Err(anyhow!("URL contains forbidden characters"));
    }

    let delimiter = input
        .find("://")
        .ok_or_else(|| anyhow!("Explicit URL authority required"))?;
    if !input[..delimiter].eq_ignore_ascii_case("https") {
        return Err(anyhow!("HTTPS required"));
    }

    let authority = input[delimiter + 3..]
        .split(['/', '?', '#'])
        .next()
        .unwrap_or("");
    if authority.is_empty() || authority.contains('@') {
        return Err(anyhow!("Missing host or forbidden userinfo"));
    }

    let url = Url::parse(input).map_err(|e| anyhow!("Invalid URL: {e}"))?;
    if url.scheme() != "https" {
        return Err(anyhow!("HTTPS required"));
    }
    if !matches!(url.host(), Some(Host::Domain(_))) {
        return Err(anyhow!("IP addresses are not allowed"));
    }
    if url.port().is_some() {
        return Err(anyhow!("Nonstandard port is not allowed"));
    }
    if !url.username().is_empty() || url.password().is_some() {
        return Err(anyhow!("Userinfo is not allowed"));
    }
    if url.fragment().is_some() {
        return Err(anyhow!("URL fragments are not allowed"));
    }

    let host = url
        .host_str()
        .ok_or_else(|| anyhow!("Explicit host required"))?;
    let normalized = host.trim_end_matches('.');
    if normalized.is_empty()
        || normalized.eq_ignore_ascii_case("localhost")
        || normalized.to_ascii_lowercase().ends_with(".localhost")
    {
        return Err(anyhow!("Localhost is not allowed"));
    }

    let permitted = allowed
        .iter()
        .filter_map(|entry| normalize_allowed_host(entry));
    if !permitted.into_iter().any(|entry| entry == normalized) {
        return Err(anyhow!("Hostname is not allowlisted"));
    }

    Ok(url)
}
#[cfg(test)]
mod tests {
    use super::*;

    fn allowed() -> Vec<String> {
        vec!["example.com".to_string(), "bücher.de".to_string()]
    }

    #[test]
    fn accepts_valid_https_url() {
        let result = validate("https://example.com/path?q=1", &allowed()).unwrap();
        assert_eq!(result.scheme(), "https");
        assert_eq!(result.host_str(), Some("example.com"));
    }

    #[test]
    fn accepts_normalized_idn_hostname() {
        let result = validate("https://xn--bcher-kva.de/", &allowed());
        assert!(result.is_ok());
    }

    #[test]
    fn rejects_host_suffix_spoof() {
        assert!(validate("https://example.com.attacker.test/", &allowed()).is_err());
    }

    #[test]
    fn rejects_userinfo() {
        assert!(validate("https://user:password@example.com/", &allowed()).is_err());
        assert!(validate("https://@example.com/", &allowed()).is_err());
    }

    #[test]
    fn rejects_private_ip_literals() {
        assert!(validate("https://127.0.0.1/", &allowed()).is_err());
        assert!(validate("https://[::1]/", &allowed()).is_err());
    }

    #[test]
    fn rejects_localhost() {
        assert!(validate("https://localhost/", &allowed()).is_err());
        assert!(validate("https://sub.localhost/", &allowed()).is_err());
    }

    #[test]
    fn rejects_nonstandard_ports() {
        assert!(validate("https://example.com:8443/", &allowed()).is_err());
    }

    #[test]
    fn accepts_standard_https_port() {
        assert!(validate("https://example.com:443/", &allowed()).is_ok());
    }

    #[test]
    fn rejects_fragments() {
        assert!(validate("https://example.com/path#fragment", &allowed()).is_err());
    }

    #[test]
    fn rejects_raw_controls_and_backslashes() {
        assert!(validate("https://example.com/\n", &allowed()).is_err());
        assert!(validate("https://example.com\\@attacker.test/", &allowed()).is_err());
    }

    #[test]
    fn rejects_missing_explicit_authority() {
        assert!(validate("https:example.com", &allowed()).is_err());
        assert!(validate("https:///example.com", &allowed()).is_err());
    }

    #[test]
    fn rejects_non_https_schemes() {
        assert!(validate("http://example.com/", &allowed()).is_err());
    }

    #[test]
    fn rejects_unlisted_host() {
        assert!(validate("https://attacker.test/", &allowed()).is_err());
    }
}
