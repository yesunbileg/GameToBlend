use anyhow::{ensure, Context, Result};
use gda_core::{valid_sha, AssetKey};
use rusqlite::{params, Connection, Transaction};
use serde_json::Value;
use std::{
    collections::HashMap,
    io::BufRead,
    path::{Component, Path},
};

pub struct Catalog {
    conn: Connection,
}
const SCHEMA:&str = "
CREATE TABLE IF NOT EXISTS sources(game TEXT NOT NULL, build TEXT NOT NULL, path TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL, PRIMARY KEY(game,build,path));
CREATE INDEX IF NOT EXISTS sources_hash ON sources(game,build,sha);
CREATE TABLE IF NOT EXISTS assets(game TEXT NOT NULL, build TEXT NOT NULL, sha TEXT NOT NULL, file TEXT NOT NULL, id INTEGER NOT NULL, kind TEXT NOT NULL, name TEXT, stale INTEGER NOT NULL DEFAULT 0, evidence TEXT NOT NULL DEFAULT '{}', PRIMARY KEY(game,build,sha,file,id));
CREATE INDEX IF NOT EXISTS assets_kind ON assets(kind,stale);
";
fn safe_relative(s: &str) -> bool {
    !s.is_empty()
        && !s.contains('\\')
        && !s.contains(':')
        && Path::new(s)
            .components()
            .all(|c| matches!(c, Component::Normal(_)))
}
impl Catalog {
    pub fn open(p: &Path) -> Result<Self> {
        Self::init(Connection::open(p)?)
    }
    pub fn memory() -> Result<Self> {
        Self::init(Connection::open_in_memory()?)
    }
    fn init(conn: Connection) -> Result<Self> {
        let v: i32 = conn.pragma_query_value(None, "user_version", |r| r.get(0))?;
        ensure!(v == 0 || v == 1, "unsupported catalog schema: {v}");
        conn.execute_batch(SCHEMA)?;
        conn.pragma_update(None, "user_version", 1)?;
        Ok(Self { conn })
    }
    pub fn count(&self) -> Result<u64> {
        Ok(self
            .conn
            .query_row("SELECT COUNT(*) FROM assets", [], |r| r.get(0))?)
    }
    pub fn stale(&self, k: &AssetKey) -> Result<bool> {
        k.validate()?;
        Ok(self.conn.query_row(
            "SELECT stale FROM assets WHERE game=? AND build=? AND sha=? AND file=? AND id=?",
            params![k.game(), k.build(), k.sha(), k.file(), k.id()],
            |r| r.get(0),
        )?)
    }
    pub fn source(
        &mut self,
        game: &str,
        build: &str,
        path: &str,
        sha: &str,
        size: u64,
    ) -> Result<()> {
        let tx = self.conn.transaction()?;
        write_source(&tx, game, build, path, sha, size)?;
        tx.commit()?;
        Ok(())
    }
    pub fn put(&mut self, k: &AssetKey, kind: &str, name: Option<&str>) -> Result<()> {
        let tx = self.conn.transaction()?;
        write_asset(&tx, k, kind, name, "{}")?;
        tx.commit()?;
        Ok(())
    }
    pub fn import_inventory(
        &mut self,
        baseline: &Value,
        reader: impl BufRead,
        game: &str,
        build: &str,
        prefix: &str,
    ) -> Result<u64> {
        let tx = self.conn.transaction()?;
        let mut hashes = HashMap::new();
        for f in baseline
            .get("files")
            .and_then(Value::as_array)
            .context("missing baseline files")?
        {
            let p = f["path"].as_str().context("missing baseline path")?;
            let hash = f["sha256"].as_str().context("missing hash")?;
            let size = f["size"].as_u64().context("missing size")?;
            write_source(&tx, game, build, p, hash, size)?;
            ensure!(hashes.insert(p, hash).is_none(), "duplicate baseline path");
        }
        let mut count = 0;
        for line in reader.lines() {
            let line = line?;
            let r: Value = serde_json::from_str(&line)
                .with_context(|| format!("inventory row {}", count + 1))?;
            let source = r["source"].as_str().context("missing source")?;
            ensure!(safe_relative(source), "invalid source path");
            let path = format!("{prefix}{source}");
            let sha = hashes
                .get(path.as_str())
                .context("source absent from baseline")?;
            let key = AssetKey::new(
                game,
                build,
                sha,
                r["container"].as_str().context("missing container")?,
                r["path_id"].as_i64().context("invalid path_id")?,
            )?;
            let name = match r.get("name") {
                Some(Value::Null) | None => None,
                Some(v) => Some(v.as_str().context("invalid name")?),
            };
            write_asset(
                &tx,
                &key,
                r["type"].as_str().context("missing type")?,
                name,
                &line,
            )?;
            count += 1;
        }
        tx.commit()?;
        Ok(count)
    }
    pub fn summary(&self) -> Result<Value> {
        let mut stmt = self.conn.prepare(
            "SELECT kind, COUNT(*) FROM assets WHERE stale=0 GROUP BY kind ORDER BY kind",
        )?;
        let mut result = serde_json::Map::new();
        for row in stmt.query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, u64>(1)?)))? {
            let (kind, n) = row?;
            result.insert(kind, Value::from(n));
        }
        Ok(Value::Object(result))
    }
}
fn write_source(tx: &Transaction<'_>, g: &str, b: &str, p: &str, h: &str, n: u64) -> Result<()> {
    ensure!(
        !g.is_empty() && !b.is_empty() && safe_relative(p) && valid_sha(h),
        "invalid source identity"
    );
    let size = i64::try_from(n)?;
    tx.execute("INSERT INTO sources VALUES(?,?,?,?,?) ON CONFLICT(game,build,path) DO UPDATE SET sha=excluded.sha,size=excluded.size",params![g,b,p,h,size])?;
    tx.execute("UPDATE assets SET stale=NOT EXISTS(SELECT 1 FROM sources WHERE sources.game=assets.game AND sources.build=assets.build AND sources.sha=assets.sha) WHERE game=? AND build=?",params![g,b])?;
    Ok(())
}
fn write_asset(
    tx: &Transaction<'_>,
    k: &AssetKey,
    t: &str,
    n: Option<&str>,
    evidence: &str,
) -> Result<()> {
    k.validate()?;
    ensure!(!t.is_empty(), "empty type");
    tx.execute("INSERT INTO assets(game,build,sha,file,id,kind,name,stale,evidence) VALUES(?,?,?,?,?,?,?,0,?) ON CONFLICT(game,build,sha,file,id) DO UPDATE SET kind=excluded.kind,name=excluded.name,evidence=excluded.evidence,stale=excluded.stale",params![k.game(),k.build(),k.sha(),k.file(),k.id(),t,n,evidence])?;
    Ok(())
}
