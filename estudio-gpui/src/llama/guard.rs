//! Atomically attach a hidden child to a private Windows job at process creation.
//! No fallback to spawning unguarded, even inside a restrictive parent job.
use std::{
    io,
    mem::{size_of, zeroed},
    os::windows::{
        ffi::OsStrExt,
        io::{AsRawHandle, FromRawHandle, OwnedHandle},
    },
    process::Command,
    ptr::{null, null_mut},
};
use winapi::um::{
    handleapi::CloseHandle,
    jobapi2::{CreateJobObjectW, SetInformationJobObject},
    processthreadsapi::*,
    synchapi::WaitForSingleObject,
    winbase::{CREATE_NO_WINDOW, EXTENDED_STARTUPINFO_PRESENT, STARTUPINFOEXW, WAIT_OBJECT_0},
    winnt::{
        JobObjectExtendedLimitInformation, HANDLE, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    },
};

pub(crate) struct Guard {
    job: Option<OwnedHandle>,
    process: OwnedHandle,
}
impl Guard {
    pub fn status(&self) -> Option<u32> {
        unsafe {
            let process = self.process.as_raw_handle().cast();
            let mut code = 0;
            if WaitForSingleObject(process, 0) == WAIT_OBJECT_0
                && GetExitCodeProcess(process, &mut code) != 0
            {
                Some(code)
            } else {
                None
            }
        }
    }
}
impl Drop for Guard {
    fn drop(&mut self) {
        // Last job handle closes here (or in the kernel on forced Studio exit).
        self.job.take();
        unsafe {
            WaitForSingleObject(self.process.as_raw_handle().cast(), 5000);
        }
    }
}

// Quote each argument for the Windows CRT. No shell, environment overrides,
// inherited handles or user-supplied command lines are used by this launcher.
fn line(cmd: &Command) -> Vec<u16> {
    let mut out = vec![];
    for arg in std::iter::once(cmd.get_program()).chain(cmd.get_args()) {
        if !out.is_empty() {
            out.push(32)
        }
        out.push(34);
        let mut slashes = 0;
        for c in arg.encode_wide() {
            if c == 92 {
                slashes += 1;
                continue;
            }
            if c == 34 {
                slashes = slashes * 2 + 1
            }
            out.extend(std::iter::repeat_n(92, slashes));
            out.push(c);
            slashes = 0;
        }
        out.extend(std::iter::repeat_n(92, slashes * 2));
        out.push(34);
    }
    out.push(0);
    out
}

fn private_job() -> io::Result<OwnedHandle> {
    unsafe {
        let raw = CreateJobObjectW(null_mut(), null());
        if raw.is_null() {
            return Err(io::Error::last_os_error());
        }
        let job = OwnedHandle::from_raw_handle(raw.cast());
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = zeroed();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            raw,
            JobObjectExtendedLimitInformation,
            (&mut limits as *mut JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
            size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        ) == 0
        {
            return Err(io::Error::last_os_error());
        }
        Ok(job)
    }
}

// The bridge blocks on stdin until the job has been attached. Never pass a
// request to a helper that could start uncontained grandchildren.
pub(crate) fn contain(child: &std::process::Child) -> io::Result<OwnedHandle> {
    let job = private_job()?;
    if unsafe {
        winapi::um::jobapi2::AssignProcessToJobObject(
            job.as_raw_handle().cast(),
            child.as_raw_handle().cast(),
        )
    } == 0
    {
        return Err(io::Error::last_os_error());
    }
    Ok(job)
}

pub(crate) fn spawn(cmd: &Command) -> io::Result<Guard> {
    const JOB_LIST: usize = 0x0002_000d; // PROC_THREAD_ATTRIBUTE_JOB_LIST (Windows 10+)
    let mut args = line(cmd);
    // The attribute buffer and handle value remain valid through CreateProcessW.
    // Job handles are non-inheritable and unnamed, and never passed to the child.
    unsafe {
        let job = private_job()?;
        let mut raw: HANDLE = job.as_raw_handle().cast();
        let mut bytes = 0;
        InitializeProcThreadAttributeList(null_mut(), 1, 0, &mut bytes);
        if bytes == 0 {
            return Err(io::Error::last_os_error());
        }
        let mut buffer = vec![0usize; bytes.div_ceil(size_of::<usize>())];
        let list = buffer.as_mut_ptr().cast();
        if InitializeProcThreadAttributeList(list, 1, 0, &mut bytes) == 0 {
            return Err(io::Error::last_os_error());
        }
        let mut si: STARTUPINFOEXW = zeroed();
        si.StartupInfo.cb = size_of::<STARTUPINFOEXW>() as u32;
        si.lpAttributeList = list;
        let mut pi: PROCESS_INFORMATION = zeroed();
        let ok = UpdateProcThreadAttribute(
            list,
            0,
            JOB_LIST,
            (&mut raw as *mut HANDLE).cast(),
            size_of::<HANDLE>(),
            null_mut(),
            null_mut(),
        ) != 0
            && CreateProcessW(
                null(),
                args.as_mut_ptr(),
                null_mut(),
                null_mut(),
                0,
                CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT,
                null_mut(),
                null(),
                &mut si.StartupInfo,
                &mut pi,
            ) != 0;
        let error = io::Error::last_os_error();
        DeleteProcThreadAttributeList(list);
        if !ok {
            return Err(error);
        }
        CloseHandle(pi.hThread);
        Ok(Guard {
            job: Some(job),
            process: OwnedHandle::from_raw_handle(pi.hProcess.cast()),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        fs,
        os::windows::process::CommandExt,
        thread,
        time::{Duration, Instant},
    };
    use winapi::um::winnt::SYNCHRONIZE;
    #[test]
    #[ignore = "helper launched only by the forced-termination test"]
    fn supervisor_fixture() {
        let Some(file) = std::env::var_os("STUDIO_GUARD_FIXTURE") else {
            return;
        };
        let mut cmd = Command::new("python.exe");
        cmd.args(["-B", "-c", "import time;time.sleep(60)"]);
        let child = spawn(&cmd).unwrap();
        let pid = unsafe { GetProcessId(child.process.as_raw_handle().cast()) };
        fs::write(file, pid.to_string()).unwrap();
        thread::sleep(Duration::from_secs(20));
    }
    #[test]
    fn demand_forced_studio_exit_closes_job() {
        let file = std::env::temp_dir().join(format!("studio-guard-{}.pid", std::process::id()));
        let _ = fs::remove_file(&file);
        let mut parent = Command::new(std::env::current_exe().unwrap())
            .args([
                "--ignored",
                "--exact",
                "llama::guard::tests::supervisor_fixture",
            ])
            .env("STUDIO_GUARD_FIXTURE", &file)
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()
            .unwrap();
        let start = Instant::now();
        let pid = loop {
            if let Some(n) = fs::read_to_string(&file)
                .ok()
                .and_then(|s| s.parse::<u32>().ok())
            {
                break n;
            }
            if start.elapsed() > Duration::from_secs(10) || parent.try_wait().unwrap().is_some() {
                let _ = parent.kill();
                let _ = parent.wait();
                panic!("fixture unavailable")
            }
            thread::sleep(Duration::from_millis(30));
        };
        let _ = fs::remove_file(&file);
        let raw = unsafe { OpenProcess(SYNCHRONIZE, 0, pid) };
        let running = !raw.is_null() && unsafe { WaitForSingleObject(raw, 0) } != WAIT_OBJECT_0;
        parent.kill().unwrap();
        parent.wait().unwrap();
        assert!(running);
        let child = unsafe { OwnedHandle::from_raw_handle(raw.cast()) };
        assert_eq!(
            unsafe { WaitForSingleObject(child.as_raw_handle().cast(), 5000) },
            WAIT_OBJECT_0
        );
    }
}
