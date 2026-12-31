use super::*;
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{Read, Write},
    path::Path,
    sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed},
};

#[derive(Clone)]
pub struct Part {
    pub path: String,
    pub size: u64,
    pub sha: String,
}

pub struct Transfer {
    pub title: String,
    pub total: u64,
    bytes: Arc<AtomicU64>,
    cancel: Arc<AtomicBool>,
    pub result: Receiver<Result<(), String>>,
}

impl Drop for Transfer {
    fn drop(&mut self) {
        self.cancel.store(true, Relaxed)
    }
}

impl Transfer {
    pub fn start(repo: String, title: String, total: u64, parts: Vec<Part>) -> Self {
        let (tx, result) = channel();
        let bytes = Arc::new(AtomicU64::new(0));
        let cancel = Arc::new(AtomicBool::new(false));
        let job = Self {
            title,
            total,
            bytes: bytes.clone(),
            cancel: cancel.clone(),
            result,
        };
        std::thread::spawn(move || {
            let _ = tx.send(install(
                &repo,
                parts,
                Path::new(llama::demand::LIBRARY),
                &bytes,
                &cancel,
            ));
        });
        job
    }

    pub fn panel(&self, cx: &mut Context<Studio>) -> Div {
        let current = self.bytes.load(Relaxed);
        let pct = 100. * current as f64 / self.total.max(1) as f64;
        let stop = self.cancel.clone();
        card()
            .child(
                row()
                    .child(title(&self.title).flex_1().truncate())
                    .child(sub(format!(
                        "{pct:.1}% · {:.2} / {:.2} GiB",
                        current as f64 / 1073741824.,
                        self.total as f64 / 1073741824.
                    )))
                    .child(
                        button(
                            if stop.load(Relaxed) {
                                "Cancelando…"
                            } else {
                                "Cancelar"
                            },
                            false,
                        )
                        .on_mouse_down(
                            MouseButton::Left,
                            cx.listener(move |_, _, _, cx| {
                                stop.store(true, Relaxed);
                                cx.notify()
                            }),
                        ),
                    ),
            )
            .child(meter(pct))
    }
}

fn safe_name(remote: &str) -> Result<&str, String> {
    let name = remote.rsplit('/').next().unwrap_or_default();
    if remote
        .split('/')
        .any(|s| s.is_empty() || s == "." || s == "..")
        || !remote
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || "-_./ ".contains(c))
        || !name.to_ascii_lowercase().ends_with(".gguf")
        || name.starts_with('.')
    {
        return Err("Nome de arquivo inválido no catálogo.".into());
    }
    Ok(name)
}

fn verify(
    mut source: impl Read,
    mut output: impl Write,
    part: &Part,
    progress: &AtomicU64,
    cancel: &AtomicBool,
) -> Result<(), String> {
    let mut sha = Sha256::new();
    let mut count = 0;
    let mut buf = vec![0u8; 1024 * 1024];
    loop {
        if cancel.load(Relaxed) {
            return Err("Download cancelado.".into());
        }
        let n = source.read(&mut buf).map_err(|e| e.to_string())?;
        if n == 0 {
            break;
        }
        count += n as u64;
        if count > part.size {
            return Err("Arquivo maior que o anunciado.".into());
        }
        output.write_all(&buf[..n]).map_err(|e| e.to_string())?;
        sha.update(&buf[..n]);
        progress.fetch_add(n as u64, Relaxed);
    }
    if count != part.size || !format!("{:x}", sha.finalize()).eq_ignore_ascii_case(&part.sha) {
        return Err(format!("Tamanho ou SHA-256 incorreto em {}.", part.path));
    }
    Ok(())
}

fn install(
    repo: &str,
    parts: Vec<Part>,
    dir: &Path,
    progress: &AtomicU64,
    cancel: &AtomicBool,
) -> Result<(), String> {
    let io = |e: std::io::Error| e.to_string();
    fs::create_dir_all(dir).map_err(io)?;
    let mut targets = vec![];
    for part in &parts {
        let path = dir.join(safe_name(&part.path)?);
        if path.exists() {
            return Err(format!("Já existe um arquivo chamado {}.", part.path));
        }
        if part.sha.len() != 64 || !part.sha.bytes().all(|b| b.is_ascii_hexdigit()) {
            return Err("O repositório não informou um SHA-256 válido.".into());
        }
        targets.push(path);
    }
    let client = reqwest::blocking::Client::builder()
        .https_only(true)
        .connect_timeout(std::time::Duration::from_secs(20))
        .timeout(std::time::Duration::from_secs(6 * 3600))
        .build()
        .map_err(|e| e.to_string())?;
    let temp = dir.join(format!(".relay-{:016x}", rand::random::<u64>()));
    fs::create_dir(&temp).map_err(io)?;
    let mut staged = vec![];
    let mut linked = vec![];
    let result = (|| {
        for (i, part) in parts.iter().enumerate() {
            if cancel.load(Relaxed) {
                return Err("Download cancelado.".into());
            }
            let response = client
                .get(format!(
                    "https://huggingface.co/{repo}/resolve/main/{}",
                    part.path
                ))
                .send()
                .and_then(|r| r.error_for_status())
                .map_err(|e| e.without_url().to_string())?;
            let file = temp.join(i.to_string());
            let mut dest = fs::File::create_new(&file).map_err(io)?;
            staged.push(file);
            verify(response, &mut dest, part, progress, cancel)?;
            dest.sync_all().map_err(io)?;
        }
        // The first shard becomes visible only after all the other parts exist.
        for (file, target) in staged.iter().zip(&targets).rev() {
            if cancel.load(Relaxed) {
                return Err("Download cancelado.".into());
            }
            fs::hard_link(file, target).map_err(io)?;
            linked.push(target);
        }
        Ok(())
    })();
    if result.is_err() {
        for path in linked {
            let _ = fs::remove_file(path);
        }
    }
    for file in staged {
        let _ = fs::remove_file(file);
    }
    let _ = fs::remove_dir(temp);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn checks_parts_before_install() {
        let mut p = Part {
            path: "test.gguf".into(),
            size: 3,
            sha: format!("{:x}", Sha256::digest(b"abc")),
        };
        let n = AtomicU64::new(0);
        let c = AtomicBool::new(false);
        assert!(verify(&b"abc"[..], Vec::new(), &p, &n, &c).is_ok());
        assert!(verify(&b"abd"[..], Vec::new(), &p, &n, &c).is_err());
        p.size = 4;
        assert!(verify(&b"abc"[..], Vec::new(), &p, &n, &c).is_err());
        c.store(true, Relaxed);
        assert!(verify(&b"abc"[..], Vec::new(), &p, &n, &c)
            .unwrap_err()
            .contains("cancelado"));
        assert!(safe_name("../x.gguf").is_err());
    }
}
