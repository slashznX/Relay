use super::*;
use portable_pty::{native_pty_system, CommandBuilder, PtySize};
use std::{
    io::{Read, Write},
    os::windows::process::CommandExt,
    path::Path,
    process::{Command, Stdio},
    sync::{Arc, Mutex},
    thread,
};

const MAX: u64 = 256 * 1024;
fn git(dir: &Path, args: &[&str]) -> Result<String, String> {
    let mut child = Command::new("git.exe")
        .current_dir(dir)
        .creation_flags(0x08000000)
        .env("GIT_TERMINAL_PROMPT", "0")
        .env("GIT_EDITOR", "false")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .args([
            "--no-pager",
            "--no-optional-locks",
            "-c",
            "core.quotepath=false",
            "-c",
            "core.fsmonitor=false",
        ])
        .args(args)
        .spawn()
        .map_err(|e| e.to_string())?;
    let mut data = Vec::new();
    let mut output = child.stdout.take().unwrap();
    let err = child.stderr.take().unwrap();
    let errors = thread::spawn(move || {
        let mut buf = Vec::new();
        let _ = err.take(8192).read_to_end(&mut buf);
        buf
    });
    let read = output.by_ref().take(MAX + 1).read_to_end(&mut data);
    drop(output);
    if data.len() as u64 > MAX || read.is_err() {
        let _ = child.kill();
    }
    let status = child.wait().map_err(|e| e.to_string())?;
    let stderr = errors.join().unwrap_or_default();
    if data.len() as u64 > MAX {
        return Err("Diff acima de 256 KiB. Revise por arquivo no terminal.".into());
    }
    read.map_err(|e| e.to_string())?;
    if !status.success() {
        return Err(
            String::from_utf8_lossy(if stderr.is_empty() { &data } else { &stderr })
                .trim()
                .to_owned(),
        );
    }
    Ok(String::from_utf8_lossy(&data).into_owned())
}

#[derive(Clone, Debug, PartialEq)]
pub(super) struct Tree {
    pub dir: PathBuf,
    pub branch: String,
}
fn trees(root: &Path) -> Result<Vec<Tree>, String> {
    let list = git(root, &["worktree", "list", "--porcelain", "-z"])?;
    let mut result = Vec::new();
    for record in list.split("\0\0") {
        let mut fields = record.split('\0');
        if let Some(dir) = fields.next().and_then(|f| f.strip_prefix("worktree ")) {
            let dir = PathBuf::from(dir);
            if dir.is_dir() {
                result.push(Tree {
                    dir,
                    branch: fields
                        .find_map(|f| f.strip_prefix("branch refs/heads/"))
                        .unwrap_or("HEAD destacado")
                        .into(),
                });
            }
        }
    }
    Ok(result)
}

#[derive(Clone, PartialEq, Debug)]
struct Index {
    tree: Tree,
    head: String,
    patch: String,
}
impl Index {
    fn read(tree: &Tree) -> Result<Self, String> {
        let head = git(&tree.dir, &["rev-parse", "HEAD"])?;
        let patch = git(
            &tree.dir,
            &[
                "diff",
                "--cached",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "--binary",
            ],
        )?;
        Ok(Self {
            tree: tree.clone(),
            head,
            patch,
        })
    }
    fn commit(&self, message: &str) -> Result<String, String> {
        if message.trim().is_empty() || self.patch.is_empty() {
            return Err("Faltam mensagem ou alterações preparadas.".into());
        }
        if &Self::read(&self.tree)? != self {
            return Err("O índice ou HEAD mudou. Atualize e revise novamente.".into());
        }
        git(&self.tree.dir, &["commit", "-m", message.trim()])
    }
}

struct Snapshot {
    tree: Tree,
    status: String,
    diff: Result<String, String>,
    staged: Result<Index, String>,
}
impl Snapshot {
    fn read(tree: Tree) -> Result<Self, String> {
        let status = git(&tree.dir, &["status", "--short", "--branch"])?;
        let diff = git(
            &tree.dir,
            &["diff", "--no-ext-diff", "--no-textconv", "--no-color"],
        );
        let staged = Index::read(&tree);
        Ok(Self {
            tree,
            status,
            diff,
            staged,
        })
    }
}

// A real ConPTY with an independent reader. Only the user's terminal field
// writes to it. Neither the model nor the history serializer gets a handle.
pub(super) struct Shell {
    child: Box<dyn portable_pty::Child + Send + Sync>,
    writer: Arc<Mutex<Box<dyn Write + Send>>>,
    _pty: Box<dyn portable_pty::MasterPty + Send>,
    screen: Arc<Mutex<vt100::Parser>>,
    input: String,
    offset: usize,
    error: String,
}
impl Shell {
    fn start(dir: &Path) -> Result<Self, String> {
        let pair = native_pty_system()
            .openpty(PtySize {
                rows: 24,
                cols: 100,
                pixel_width: 0,
                pixel_height: 0,
            })
            .map_err(|e| e.to_string())?;
        let mut cmd =
            CommandBuilder::new(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe");
        cmd.args([
            "-NoLogo",
            "-NoProfile",
            "-NoExit",
            "-Command",
            "Remove-Module PSReadLine -ErrorAction SilentlyContinue",
        ]);
        cmd.cwd(dir);
        let mut reader = pair.master.try_clone_reader().map_err(|e| e.to_string())?;
        let writer = Arc::new(Mutex::new(
            pair.master.take_writer().map_err(|e| e.to_string())?,
        ));
        let reply = writer.clone();
        let child = pair.slave.spawn_command(cmd).map_err(|e| e.to_string())?;
        drop(pair.slave);
        let screen = Arc::new(Mutex::new(vt100::Parser::new(24, 100, 2000)));
        let shared = screen.clone();
        thread::spawn(move || {
            // ConPTY can request the initial cursor position before starting PowerShell.
            // Read the prefix across pipe fragments, preserving normal output on older Windows.
            let mut prefix = [0; 4];
            if reader.read_exact(&mut prefix).is_err() {
                return;
            }
            if &prefix == b"\x1b[6n" {
                let _ = reply.lock().unwrap().write_all(b"\x1b[1;1R");
            } else {
                shared.lock().unwrap().process(&prefix);
            }
            drop(reply);
            let mut buf = [0; 8192];
            while let Ok(n) = reader.read(&mut buf) {
                if n == 0 {
                    break;
                }
                shared.lock().unwrap().process(&buf[..n]);
            }
        });
        Ok(Self {
            child,
            writer,
            _pty: pair.master,
            screen,
            input: String::new(),
            offset: 0,
            error: String::new(),
        })
    }
    fn send(&mut self, text: &str) {
        self.offset = 0;
        let mut writer = self.writer.lock().unwrap();
        if let Err(e) = writer
            .write_all(text.as_bytes())
            .and_then(|_| writer.flush())
        {
            self.error = e.to_string()
        }
    }
    fn output(&mut self) -> String {
        let mut parser = self.screen.lock().unwrap();
        parser.screen_mut().set_scrollback(self.offset);
        self.offset = parser.screen().scrollback();
        let text = parser.screen().contents();
        parser.screen_mut().set_scrollback(0);
        text
    }
}
impl Drop for Shell {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn terminal_keeps_session_and_exits() {
        let mut sh = Shell::start(&std::env::temp_dir()).unwrap();
        let boot = Instant::now();
        while !sh.output().contains("PS ") {
            assert!(boot.elapsed().as_secs() < 12, "{}", sh.output());
            thread::sleep(Duration::from_millis(40));
        }
        sh.send("$studioValue=6*7\r");
        sh.send("Write-Output ('RESULT-' + $studioValue)\r");
        let start = Instant::now();
        loop {
            let output = sh.output();
            if output.contains("RESULT-42") {
                break;
            }
            assert!(start.elapsed().as_secs() < 12, "{output}");
            thread::sleep(Duration::from_millis(70));
        }
        sh.send("exit\r");
        let start = Instant::now();
        while sh.child.try_wait().unwrap().is_none() {
            assert!(start.elapsed().as_secs() < 5);
            thread::sleep(Duration::from_millis(20));
        }
    }
    #[test]
    fn review_detects_drift_and_commits_only_staged_in_temporary_repo() {
        let root = std::env::temp_dir().join(format!("studio-repo-{}", std::process::id()));
        fs::create_dir(&root).unwrap();
        let run = |args: &[&str]| git(&root, args).unwrap();
        run(&["init", "-b", "teste"]);
        run(&["config", "user.email", "fixture@example.invalid"]);
        run(&["config", "user.name", "Fixture"]);
        run(&["config", "commit.gpgsign", "false"]);
        run(&["config", "core.hooksPath", "disabled-hooks"]);
        run(&["commit", "--allow-empty", "-m", "Fixture"]);
        run(&["worktree", "add", "-b", "outro", "segunda"]);
        let list = trees(&root).unwrap();
        assert_eq!(list.len(), 2);
        let t = &list[0];
        assert_eq!(t.branch, "teste");
        fs::write(root.join("a.txt"), "um\n").unwrap();
        run(&["add", "--", "a.txt"]);
        let first = Index::read(t).unwrap();
        assert!(first.patch.contains("+um"));
        fs::write(root.join("a.txt"), "dois\n").unwrap();
        run(&["add", "--", "a.txt"]);
        assert!(first.commit("recusar").is_err());
        let index = Index::read(t).unwrap();
        fs::write(root.join("a.txt"), "três\n").unwrap();
        index.commit("somente preparado").unwrap();
        assert_eq!(run(&["show", "HEAD:a.txt"]).trim(), "dois");
        assert!(Snapshot::read(t.clone())
            .unwrap()
            .diff
            .unwrap()
            .contains("+três"));
        assert_eq!(root.parent().unwrap(), std::env::temp_dir());
        fs::remove_dir_all(&root).unwrap();
    }
}

pub fn git_pub(dir: &Path, args: &[&str]) -> Result<String, String> {
    git(dir, args)
}
