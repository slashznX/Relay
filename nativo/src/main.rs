use windows::core::Result;
use windows::Win32::{
    Foundation::{HWND, POINT},
    System::Com::*,
    UI::{Accessibility::*, WindowsAndMessaging::*},
};

fn elemento(ui: &IUIAutomation) -> Result<IUIAutomationElement> {
    if let Ok(h) = std::env::var("APOIO_HWND") {
        if let Ok(hwnd) = h.parse::<isize>() {
            return unsafe { ui.ElementFromHandle(HWND(hwnd as *mut _)) };
        }
    }
    let mut pos = POINT::default();
    unsafe {
        GetCursorPos(&mut pos)?;
        ui.ElementFromPoint(pos)
    }
}

fn permitido(el: &IUIAutomationElement) -> Result<bool> {
    unsafe {
        let pid = el.CurrentProcessId()?;
        if let Ok(limite) = std::env::var("APOIO_PID") {
            if limite.parse::<i32>().ok() != Some(pid) {
                return Ok(false);
            }
        }
        if el.CurrentIsPassword()?.as_bool() || el.CurrentIsOffscreen()?.as_bool() {
            return Ok(false);
        }
        let tipo = el.CurrentControlType()?;
        Ok(tipo == UIA_TextControlTypeId || tipo == UIA_EditControlTypeId)
    }
}

fn valor_edit(el: &IUIAutomationElement) -> String {
    unsafe {
        if let Ok(vp) = el.GetCurrentPatternAs::<IUIAutomationValuePattern>(UIA_ValuePatternId) {
            vp.CurrentValue().map(|v| v.to_string()).unwrap_or_default()
        } else {
            el.CurrentName().map(|v| v.to_string()).unwrap_or_default()
        }
    }
}

fn executar() -> Result<()> {
    let ui: IUIAutomation =
        unsafe { CoCreateInstance(&CUIAutomation, None, CLSCTX_INPROC_SERVER)? };
    let item = elemento(&ui)?;
    if !permitido(&item)? {
        return Ok(());
    }
    let pid = unsafe { item.CurrentProcessId()? };
    let tipo = unsafe { item.CurrentControlType()? };
    if tipo == UIA_EditControlTypeId {
        let v = valor_edit(&item);
        println!("E:{v}|{pid}");
        return Ok(());
    }
    let nome = unsafe { item.CurrentName()? }.to_string();
    if nome.trim().is_empty() || nome.chars().count() > 1600 {
        return Ok(());
    }
    std::thread::sleep(std::time::Duration::from_millis(200));
    let atual = elemento(&ui)?;
    if permitido(&atual)?
        && unsafe {
            ui.CompareElements(&item, &atual)?.as_bool()
                && atual.CurrentName().map(|v| v.to_string()).unwrap_or_default() == nome
        }
    {
        println!("T:{nome}|{pid}");
    }
    Ok(())
}

fn main() {
    unsafe {
        if CoInitializeEx(None, COINIT_MULTITHREADED).is_err() {
            return;
        }
        let _ = executar();
        CoUninitialize();
    }
}