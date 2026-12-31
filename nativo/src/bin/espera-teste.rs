// Protótipo isolado para experimentos.comparar_espera. Handles herdados do ensaio.
use std::{
    ffi::{c_char, c_void, CString},
    io::{self, Write},
    process::Command,
    ptr,
};
use windows::Win32::UI::WindowsAndMessaging::{PeekMessageW, MSG, PM_REMOVE, WM_HOTKEY};

type Ptr = *mut c_void;
#[link(name = "winsqlite3")]
extern "C" {
    fn sqlite3_open_v2(path: *const c_char, db: *mut Ptr, flags: i32, vfs: Ptr) -> i32;
    fn sqlite3_close(db: Ptr) -> i32;
    fn sqlite3_busy_timeout(db: Ptr, ms: i32) -> i32;
    fn sqlite3_prepare_v2(db: Ptr, sql: *const c_char, len: i32, stmt: *mut Ptr, tail: Ptr) -> i32;
    fn sqlite3_step(stmt: Ptr) -> i32;
    fn sqlite3_finalize(stmt: Ptr) -> i32;
    fn sqlite3_column_text(stmt: Ptr, col: i32) -> *const c_char;
}
#[link(name = "kernel32")]
extern "system" {
    fn GetLocalTime(st: *mut SystemTime);
}
#[repr(C)]
struct SystemTime {
    year: u16,
    month: u16,
    day_of_week: u16,
    day: u16,
    hour: u16,
    minute: u16,
    second: u16,
    milliseconds: u16,
}
#[link(name = "user32")]
extern "system" {
    fn RegisterHotKey(hwnd: Ptr, id: i32, flags: u32, vk: u32) -> i32;
    fn UnregisterHotKey(hwnd: Ptr, id: i32) -> i32;
    fn MsgWaitForMultipleObjects(
        n: u32,
        handles: *const usize,
        all: i32,
        ms: u32,
        mask: u32,
    ) -> u32;
}

fn now_iso() -> String {
    let mut st = SystemTime {
        year: 0, month: 0, day_of_week: 0, day: 0,
        hour: 0, minute: 0, second: 0, milliseconds: 0,
    };
    unsafe { GetLocalTime(&mut st) };
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}",
        st.year, st.month, st.day, st.hour, st.minute, st.second
    )
}


fn vencido(arquivo: &CString) -> bool {
    let sql = c"SELECT horario FROM tarefas WHERE feita=0 AND avisada=0";
    let mut db = ptr::null_mut();
    unsafe {
        if sqlite3_open_v2(arquivo.as_ptr(), &mut db, 1, ptr::null_mut()) != 0 {
            return false;
        }
        sqlite3_busy_timeout(db, 200);
        let mut stmt = ptr::null_mut();
        if sqlite3_prepare_v2(db, sql.as_ptr(), -1, &mut stmt, ptr::null_mut()) != 0 {
            sqlite3_close(db);
            return false;
        }
        let now = now_iso();
        let mut found = false;
        while sqlite3_step(stmt) == 100 {
            let t = sqlite3_column_text(stmt, 0);
            if !t.is_null() {
                let h = std::ffi::CStr::from_ptr(t as *const c_char).to_string_lossy();
                let hcmp = if h.len() >= 19 { &h[..19] } else { &h };
                if hcmp <= now.as_str() {
                    found = true;
                    break;
                }
            }
        }
        sqlite3_finalize(stmt);
        sqlite3_close(db);
        found
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let dir = args.next().unwrap();
    let db = CString::new(format!("{}\\agenda.sqlite3", dir)).unwrap();
    let handles: [usize; 2] = std::array::from_fn(|_| args.next().unwrap().parse().unwrap());
    let mut registrado = false;
    println!("pronto");
    io::stdout().flush().unwrap();
    let abrir = unsafe {
        let zero = ptr::null_mut();
        let acao = 'espera: loop {
            if vencido(&db) {
                break true;
            }
            if !registrado {
                if RegisterHotKey(zero, 1, 0x4003, 74) != 0 {
                    registrado = true;
                    println!("hotkey");
                    io::stdout().flush().unwrap();
                }
            }
            match MsgWaitForMultipleObjects(2, handles.as_ptr(), 0, 15000, 0x80) {
                0 => break true,
                1 => break false,
                258 => continue,
                2 => {
                    let mut msg = MSG::default();
                    while PeekMessageW(&mut msg, None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE).as_bool() {
                        if registrado && msg.wParam.0 == 1 && msg.lParam.0 == (74 << 16 | 3) {
                            break 'espera true;
                        }
                    }
                }
                _ => panic!("erro na espera"),
            }
        };
        if registrado {
            UnregisterHotKey(zero, 1);
        }
        acao
    };
    if abrir {
        let python = args.next().unwrap();
        assert!(Command::new(python).args(args).status().unwrap().success());
    }
}
