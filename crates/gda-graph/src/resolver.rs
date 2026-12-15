use std::path::{Component, Path};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FileIdentity {
    pub source: String,
    pub container: String,
}

pub fn resolve<'a>(
    current: &FileIdentity,
    external_path: &str,
    guid: [u8; 16],
    files: &'a [FileIdentity],
) -> Result<&'a FileIdentity, String> {
    if guid != [0u8; 16] {
        let (marker, name) = match external_path {
            "Library/unity default resources" => (14, "unity default resources"),
            "Resources/unity_builtin_extra" => (15, "unity_builtin_extra"),
            _ => return Err("unsupported GUID".into()),
        };
        let mut expected = [0u8; 16];
        expected[8] = marker;
        if guid != expected || !current.source.starts_with("mognol/") {
            return Err("unsupported GUID".into());
        }
        let source = format!("mognol/Resources/{name}");
        let mut found = files
            .iter()
            .filter(|f| f.source == source && f.container == name);
        let file = found.next().ok_or("missing player resource")?;
        if found.next().is_some() {
            return Err("ambiguous player resource".into());
        }
        return Ok(file);
    }

    if external_path.is_empty() || external_path.contains('\\') || external_path.contains('\0') {
        return Err("unsupported path".to_string());
    }

    if let Some(rest) = external_path.strip_prefix("archive:/") {
        let parts: Vec<&str> = rest.split('/').collect();

        if parts.len() != 2
            || parts
                .iter()
                .any(|part| part.is_empty() || *part == "." || *part == "..")
        {
            return Err("invalid archive path".to_string());
        }

        // The archive root is an actual serialized node, not the filesystem bundle name.
        // Require a unique root and exact child in that same original source.
        let root = parts[0];
        let child = parts[1];
        let mut roots = files.iter().filter(|f| f.container == root);
        let anchor = roots.next().ok_or("archive root not found")?;
        if roots.next().is_some() {
            return Err("ambiguous archive node identity".into());
        }
        let mut matches = files
            .iter()
            .filter(|f| f.source == anchor.source && f.container == child);
        let found = matches.next().ok_or("archive child not found")?;
        if matches.next().is_some() {
            return Err("ambiguous archive node identity".into());
        }
        return Ok(found);
    }

    let path = Path::new(external_path);
    let mut components = path.components();

    let filename = match (components.next(), components.next()) {
        (Some(Component::Normal(name)), None) => name
            .to_str()
            .ok_or_else(|| "invalid filename".to_string())?,
        _ => return Err("unsupported external path".to_string()),
    };

    if filename.is_empty() || filename == "." || filename == ".." {
        return Err("invalid filename".to_string());
    }

    let current_parent = Path::new(&current.source).parent().unwrap_or(Path::new(""));

    let mut matches = files.iter().filter(|file| {
        let source = Path::new(&file.source);
        source.parent().unwrap_or(Path::new("")) == current_parent
            && source.file_name().and_then(|name| name.to_str()) == Some(filename)
            && file.container == filename
    });

    let found = matches
        .next()
        .ok_or_else(|| "sibling file not found".to_string())?;

    if matches.next().is_some() {
        return Err("ambiguous sibling file identity".to_string());
    }

    Ok(found)
}
#[cfg(test)]
mod tests {
    use super::*;

    fn identity(source: &str, container: &str) -> FileIdentity {
        FileIdentity {
            source: source.to_string(),
            container: container.to_string(),
        }
    }

    const ZERO_GUID: [u8; 16] = [0; 16];

    #[test]
    fn resolves_exact_archive_identity() {
        let files = vec![
            identity("mognol/StreamingAssets/Standalone/Bundles/base", "CAB-X"),
            identity("other", "other"),
        ];
        let current = identity("CAB-X", "CAB-X");

        let result = resolve(&current, "archive:/CAB-X/CAB-X", ZERO_GUID, &files);
        assert_eq!(result.unwrap(), &files[0]);
    }

    #[test]
    fn archive_identity_requires_exact_match() {
        let files = vec![identity("bundle_path", "CAB-X-extra")];
        let current = identity("CAB-X", "CAB-X");

        assert!(resolve(&current, "archive:/CAB-X/CAB-X", ZERO_GUID, &files).is_err());
    }

    #[test]
    fn rejects_missing_archive_node() {
        let files = vec![identity("OTHER", "OTHER")];
        let current = identity("CAB-X", "CAB-X");

        assert!(resolve(&current, "archive:/CAB-X/CAB-X", ZERO_GUID, &files).is_err());
    }

    #[test]
    fn rejects_ambiguous_archive_identity() {
        let files = vec![identity("CAB-X", "CAB-X"), identity("CAB-X", "CAB-X")];
        let current = identity("CAB-X", "CAB-X");

        let result = resolve(&current, "archive:/CAB-X/CAB-X", ZERO_GUID, &files);
        assert_eq!(result.unwrap_err(), "ambiguous archive node identity");
    }

    #[test]
    fn resolves_exact_scene_shared_assets_in_same_archive() {
        let files = vec![
            identity("bundle-a", "BuildPlayer-Town"),
            identity("bundle-a", "BuildPlayer-Town.sharedAssets"),
            identity("bundle-b", "BuildPlayer-Town.sharedAssets"),
        ];
        assert_eq!(
            resolve(
                &files[0],
                "archive:/BuildPlayer-Town/BuildPlayer-Town.sharedAssets",
                ZERO_GUID,
                &files
            )
            .unwrap(),
            &files[1]
        );
        assert!(resolve(
            &files[0],
            "archive:/BuildPlayer-Town/missing",
            ZERO_GUID,
            &files
        )
        .is_err());
    }
    #[test]
    fn resolves_standalone_sibling() {
        let files = vec![
            identity("dir/current.bin", "current.bin"),
            identity("dir/external.bin", "external.bin"),
            identity("other/external.bin", "external.bin"),
        ];
        let current = identity("dir/current.bin", "current.bin");

        let result = resolve(&current, "external.bin", ZERO_GUID, &files);
        assert_eq!(result.unwrap(), &files[1]);
    }

    #[test]
    fn standalone_resolution_requires_container_filename() {
        let files = vec![identity("dir/external.bin", "wrong.bin")];
        let current = identity("dir/current.bin", "current.bin");

        assert!(resolve(&current, "external.bin", ZERO_GUID, &files).is_err());
    }

    #[test]
    fn standalone_resolution_requires_sibling() {
        let files = vec![identity("other/external.bin", "external.bin")];
        let current = identity("dir/current.bin", "current.bin");

        assert!(resolve(&current, "external.bin", ZERO_GUID, &files).is_err());
    }

    #[test]
    fn rejects_ambiguous_siblings() {
        let files = vec![
            identity("dir/external.bin", "external.bin"),
            identity("dir/external.bin", "external.bin"),
        ];
        let current = identity("dir/current.bin", "current.bin");

        let result = resolve(&current, "external.bin", ZERO_GUID, &files);
        assert_eq!(result.unwrap_err(), "ambiguous sibling file identity");
    }

    #[test]
    fn builtin_requires_both_guid_and_exact_player_resource() {
        let current = identity("mognol/level0", "level0");
        let default = identity(
            "mognol/Resources/unity default resources",
            "unity default resources",
        );
        let extra = identity(
            "mognol/Resources/unity_builtin_extra",
            "unity_builtin_extra",
        );
        let files = [default.clone(), extra.clone()];
        let mut guid = ZERO_GUID;
        guid[8] = 14;
        let path = "Library/unity default resources";
        assert_eq!(resolve(&current, path, guid, &files).unwrap(), &default);
        assert!(resolve(&current, path, guid, &[default.clone(), default]).is_err());
        assert!(resolve(
            &current,
            path,
            guid,
            &[identity(
                "other/Resources/unity default resources",
                "unity default resources"
            )]
        )
        .is_err());
        guid[8] = 15;
        assert!(resolve(&current, path, guid, &files).is_err());
        assert_eq!(
            resolve(&current, "Resources/unity_builtin_extra", guid, &files).unwrap(),
            &extra
        );
        guid[9] = 1;
        assert!(resolve(&current, "Resources/unity_builtin_extra", guid, &files).is_err());
    }
    #[test]
    fn rejects_nonzero_guid() {
        let files = vec![identity("CAB-X", "CAB-X")];
        let current = identity("CAB-X", "CAB-X");
        let mut guid = ZERO_GUID;
        guid[0] = 1;

        assert_eq!(
            resolve(&current, "archive:/CAB-X/CAB-X", guid, &files).unwrap_err(),
            "unsupported GUID"
        );
    }

    #[test]
    fn rejects_archive_traversal() {
        let files = vec![identity("CAB-X", "CAB-X")];
        let current = identity("CAB-X", "CAB-X");

        for path in [
            "archive:/../CAB-X",
            "archive:/CAB-X/..",
            "archive:/CAB-X/./CAB-X",
            "archive:/CAB-X//CAB-X",
            "archive:/CAB-X/CAB-X/extra",
        ] {
            assert!(
                resolve(&current, path, ZERO_GUID, &files).is_err(),
                "{}",
                path
            );
        }
    }

    #[test]
    fn rejects_standalone_traversal_and_absolute_paths() {
        let files = vec![identity("dir/external.bin", "external.bin")];
        let current = identity("dir/current.bin", "current.bin");

        for path in [
            "../external.bin",
            "dir/external.bin",
            "/external.bin",
            "./external.bin",
            "",
            "external\\bin",
        ] {
            assert!(
                resolve(&current, path, ZERO_GUID, &files).is_err(),
                "{}",
                path
            );
        }
    }

    #[test]
    fn rejects_unsupported_archive_schemes() {
        let files = vec![identity("CAB-X", "CAB-X")];
        let current = identity("CAB-X", "CAB-X");

        assert!(resolve(&current, "archive://CAB-X/CAB-X", ZERO_GUID, &files).is_err());
        assert!(resolve(&current, "file:/CAB-X", ZERO_GUID, &files).is_err());
    }
}
