//! Captura de tela pela GPU no Windows via DXGI Desktop Duplication.
//!
//! DLL sem dependências além do Windows, chamada pelo Python com ctypes.
//! Exporta:
//!   captura_listar(out, cap) -> bytes escritos ou -tamanho necessário
//!   captura_abrir(indice) -> handle (0 se falhar)
//!   captura_quadro(handle, out, cap, &w, &h, &stride, timeout_ms)
//!       1 = quadro novo copiado em BGRA; 0 = sem quadro novo até o timeout;
//!       -1 = Access Lost (tela bloqueada, troca de modo, etc.); -2 = outro erro.
//!   captura_fechar(handle)
//!   captura_erro(out, cap) -> texto do último erro
//!
//! O quadro é copiado da textura da GPU para uma textura de leitura (staging)
//! e então para a memória do processo em BGRA (linhas alinhadas por width*4).

use std::ffi::c_void;
use std::sync::Mutex;

use windows::core::Interface;
use windows::Win32::Foundation::{HMODULE, RECT};
use windows::Win32::Graphics::Direct3D::D3D_DRIVER_TYPE_UNKNOWN;
use windows::Win32::Graphics::Direct3D11::{
    D3D11CreateDevice, ID3D11Device, ID3D11DeviceContext, ID3D11Texture2D, D3D11_CPU_ACCESS_READ,
    D3D11_CREATE_DEVICE_BGRA_SUPPORT, D3D11_MAPPED_SUBRESOURCE, D3D11_MAP_READ,
    D3D11_SDK_VERSION, D3D11_TEXTURE2D_DESC, D3D11_USAGE_STAGING,
};
use windows::Win32::Graphics::Dxgi::Common::DXGI_FORMAT_B8G8R8A8_UNORM;
use windows::Win32::Graphics::Dxgi::{
    CreateDXGIFactory1, IDXGIAdapter1, IDXGIFactory1, IDXGIOutput, IDXGIOutput1, IDXGIResource,
    DXGI_ERROR_ACCESS_LOST, DXGI_ERROR_WAIT_TIMEOUT,
};

static ULTIMO_ERRO: Mutex<String> = Mutex::new(String::new());

fn anotar(msg: String) {
    if let Ok(mut e) = ULTIMO_ERRO.lock() {
        *e = msg;
    }
}

struct Saida {
    indice: usize,
    adaptador: usize,
    saida_no_adaptador: u32,
    nome: String,
    x: i32,
    y: i32,
    largura: i32,
    altura: i32,
    principal: bool,
}

fn listar_saidas() -> Result<Vec<Saida>, String> {
    unsafe {
        let factory: IDXGIFactory1 = CreateDXGIFactory1().map_err(|e| format!("DXGI: {e}"))?;
        let mut achados = Vec::new();
        let mut ia = 0u32;
        while let Ok(adapter) = factory.EnumAdapters1(ia) {
            let mut io = 0u32;
            while let Ok(output) = adapter.EnumOutputs(io) {
                if let Ok(desc) = output.GetDesc() {
                    if desc.AttachedToDesktop.as_bool() {
                        let nome = String::from_utf16_lossy(
                            &desc.DeviceName[..desc.DeviceName.iter().position(|&c| c == 0).unwrap_or(32)],
                        );
                        let r: RECT = desc.DesktopCoordinates;
                        let largura = r.right - r.left;
                        let altura = r.bottom - r.top;
                        let principal = r.left <= 0 && r.top <= 0 && r.right > 0 && r.bottom > 0;
                        achados.push(Saida {
                            indice: achados.len(),
                            adaptador: ia as usize,
                            saida_no_adaptador: io,
                            nome: nome.trim_matches('\u{0}').to_string(),
                            x: r.left,
                            y: r.top,
                            largura,
                            altura,
                            principal,
                        });
                    }
                }
                io += 1;
            }
            ia += 1;
        }
        Ok(achados)
    }
}

fn escapar_json(s: &str) -> String {
    s.replace('\\', "\\\\").replace('"', "\\\"")
}

fn json_saidas(saidas: &[Saida]) -> String {
    let mut itens = Vec::new();
    for s in saidas {
        itens.push(format!(
            "{{\"indice\":{},\"nome\":\"{}\",\"x\":{},\"y\":{},\"largura\":{},\"altura\":{},\"principal\":{}}}",
            s.indice,
            escapar_json(&s.nome),
            s.x,
            s.y,
            s.largura,
            s.altura,
            if s.principal { "true" } else { "false" }
        ));
    }
    format!("[{}]", itens.join(","))
}

fn escrever_saida(texto: &str, out: *mut u8, cap: usize) -> i32 {
    let bytes = texto.as_bytes();
    if out.is_null() || cap < bytes.len() {
        return -(bytes.len() as i32);
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
    }
    bytes.len() as i32
}

#[no_mangle]
pub extern "system" fn captura_listar(out: *mut u8, cap: usize) -> i32 {
    match listar_saidas() {
        Ok(saidas) => escrever_saida(&json_saidas(&saidas), out, cap),
        Err(e) => {
            anotar(e);
            -1000
        }
    }
}

struct Duplicador {
    device: ID3D11Device,
    context: ID3D11DeviceContext,
    duplication: windows::Win32::Graphics::Dxgi::IDXGIOutputDuplication,
    staging: Option<ID3D11Texture2D>,
    largura: u32,
    altura: u32,
    ultima_chamada: Option<std::time::Instant>,
    ultimo_presente: i64,
}

#[no_mangle]
pub extern "system" fn captura_abrir(indice: i32) -> isize {
    unsafe {
        let factory: IDXGIFactory1 = match CreateDXGIFactory1() {
            Ok(f) => f,
            Err(e) => {
                anotar(format!("DXGI: {e}"));
                return 0;
            }
        };
        let saidas = match listar_saidas() {
            Ok(s) => s,
            Err(e) => {
                anotar(e);
                return 0;
            }
        };
        let Some(saida) = saidas.get(indice.max(0) as usize) else {
            anotar(format!("Monitor {indice} não encontrado."));
            return 0;
        };
        let adapter: IDXGIAdapter1 = match factory.EnumAdapters1(saida.adaptador as u32) {
            Ok(a) => a,
            Err(e) => {
                anotar(format!("Adaptador: {e}"));
                return 0;
            }
        };
        let output: IDXGIOutput = match adapter.EnumOutputs(saida.saida_no_adaptador) {
            Ok(o) => o,
            Err(e) => {
                anotar(format!("Saída: {e}"));
                return 0;
            }
        };
        let mut device: Option<ID3D11Device> = None;
        let mut context: Option<ID3D11DeviceContext> = None;
        if let Err(e) = D3D11CreateDevice(
            Some(&windows::Win32::Graphics::Dxgi::IDXGIAdapter::from(adapter)),
            D3D_DRIVER_TYPE_UNKNOWN,
            HMODULE::default(),
            D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            None,
            D3D11_SDK_VERSION,
            Some(&mut device),
            None,
            Some(&mut context),
        ) {
            anotar(format!("D3D11: {e}"));
            return 0;
        }
        let (Some(device), Some(context)) = (device, context) else {
            anotar("D3D11 sem dispositivo.".to_string());
            return 0;
        };
        let output1: IDXGIOutput1 = match output.cast() {
            Ok(o) => o,
            Err(e) => {
                anotar(format!("IDXGIOutput1: {e}"));
                return 0;
            }
        };
        let duplication = match output1.DuplicateOutput(&device) {
            Ok(d) => d,
            Err(e) => {
                anotar(format!("DuplicateOutput: {e}"));
                return 0;
            }
        };
        let dup = Duplicador {
            device,
            context,
            duplication,
            staging: None,
            largura: saida.largura.max(0) as u32,
            altura: saida.altura.max(0) as u32,
            ultima_chamada: None,
            ultimo_presente: 0,
        };
        Box::into_raw(Box::new(dup)) as isize
    }
}

#[no_mangle]
pub extern "system" fn captura_quadro(
    handle: isize,
    out: *mut u8,
    cap: usize,
    largura_out: *mut u32,
    altura_out: *mut u32,
    stride_out: *mut u32,
    timeout_ms: u32,
    largura_alvo: u32,
) -> i32 {
    if handle == 0 || out.is_null() {
        return -2;
    }
    unsafe {
        let dup = &mut *(handle as *mut Duplicador);
        if let Some(t) = dup.ultima_chamada {
            if t.elapsed().as_millis() < 33 {
                return 0;
            }
        }
        dup.ultima_chamada = Some(std::time::Instant::now());
        let mut info = windows::Win32::Graphics::Dxgi::DXGI_OUTDUPL_FRAME_INFO::default();
        let mut resource: Option<IDXGIResource> = None;
        match dup.duplication.AcquireNextFrame(timeout_ms, &mut info, &mut resource) {
            Ok(()) => {}
            Err(e) if e.code() == DXGI_ERROR_WAIT_TIMEOUT => return 0,
            Err(e) if e.code() == DXGI_ERROR_ACCESS_LOST => {
                anotar("Tela bloqueada ou saída perdida (Access Lost).".to_string());
                return -1;
            }
            Err(e) => {
                anotar(format!("AcquireNextFrame: {e}"));
                return -2;
            }
        }
        let presente: i64 = info.LastPresentTime;
        if presente != 0 && presente == dup.ultimo_presente {
            let _ = dup.duplication.ReleaseFrame();
            return 0;
        }
        if presente != 0 {
            dup.ultimo_presente = presente;
        }
        let Some(resource) = resource else {
            let _ = dup.duplication.ReleaseFrame();
            return 0;
        };
        let textura: ID3D11Texture2D = match resource.cast() {
            Ok(t) => t,
            Err(e) => {
                let _ = dup.duplication.ReleaseFrame();
                anotar(format!("Textura: {e}"));
                return -2;
            }
        };
        let mut desc = D3D11_TEXTURE2D_DESC::default();
        textura.GetDesc(&mut desc);
        let w = desc.Width;
        let h = desc.Height;
        let precisa_nova = match &dup.staging {
            Some(st) => {
                let mut d = D3D11_TEXTURE2D_DESC::default();
                st.GetDesc(&mut d);
                d.Width != w || d.Height != h
            }
            None => true,
        };
        if precisa_nova {
            let sdesc = D3D11_TEXTURE2D_DESC {
                Width: w,
                Height: h,
                MipLevels: 1,
                ArraySize: 1,
                Format: DXGI_FORMAT_B8G8R8A8_UNORM,
                SampleDesc: windows::Win32::Graphics::Dxgi::Common::DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                Usage: D3D11_USAGE_STAGING,
                BindFlags: 0,
                CPUAccessFlags: D3D11_CPU_ACCESS_READ.0 as u32,
                MiscFlags: 0,
            };
            let mut staging: Option<ID3D11Texture2D> = None;
            if let Err(e) = dup.device.CreateTexture2D(&sdesc, None, Some(&mut staging)) {
                let _ = dup.duplication.ReleaseFrame();
                anotar(format!("Staging: {e}"));
                return -2;
            }
            dup.staging = staging;
            dup.largura = w;
            dup.altura = h;
        }
        let Some(staging) = dup.staging.as_ref() else {
            let _ = dup.duplication.ReleaseFrame();
            return -2;
        };
        dup.context.CopyResource(staging, &textura);
        let _ = dup.duplication.ReleaseFrame();
        let mut map = D3D11_MAPPED_SUBRESOURCE::default();
        if let Err(e) = dup.context.Map(staging, 0, D3D11_MAP_READ, 0, Some(&mut map)) {
            anotar(format!("Map: {e}"));
            return -2;
        }
        let origem = map.pData as *const u8;
        let pitch = map.RowPitch as usize;
        let (ow, oh) = if largura_alvo > 0 && largura_alvo < w {
            (largura_alvo, ((h as u64 * largura_alvo as u64 + w as u64 / 2) / w as u64).max(1) as u32)
        } else {
            (w, h)
        };
        let linha_saida = (ow as usize) * 4;
        let total = linha_saida * (oh as usize);
        let resultado = if cap < total {
            -3
        } else if ow == w && oh == h {
            for y in 0..(h as usize) {
                std::ptr::copy_nonoverlapping(origem.add(y * pitch), out.add(y * linha_saida), linha_saida);
            }
            1
        } else {
            reduzir_bgra(origem, pitch, w, h, out, ow, oh);
            1
        };
        if resultado == 1 {
            if !largura_out.is_null() {
                *largura_out = ow;
            }
            if !altura_out.is_null() {
                *altura_out = oh;
            }
            if !stride_out.is_null() {
                *stride_out = linha_saida as u32;
            }
        }
        dup.context.Unmap(staging, 0);
        resultado
    }
}

/// Redução por média de caixa (box filter) em BGRA, direto para a largura de envio.
/// Evita copiar e redimensionar 20 MB em Python a cada quadro.
unsafe fn reduzir_bgra(origem: *const u8, pitch: usize, w: u32, h: u32, out: *mut u8, ow: u32, oh: u32) {
    let mut xs = vec![(0usize, 0usize); ow as usize];
    for ox in 0..ow as usize {
        let x0 = (ox as u64 * w as u64 / ow as u64) as usize;
        let x1 = (((ox as u64 + 1) * w as u64 + ow as u64 - 1) / ow as u64).min(w as u64) as usize;
        xs[ox] = (x0, x1.max(x0 + 1).min(w as usize));
    }
    let linha_saida = (ow as usize) * 4;
    for oy in 0..oh as usize {
        let y0 = (oy as u64 * h as u64 / oh as u64) as usize;
        let y1 = (((oy as u64 + 1) * h as u64 + oh as u64 - 1) / oh as u64).min(h as u64) as usize;
        let y1 = y1.max(y0 + 1).min(h as usize);
        let dest = out.add(oy * linha_saida);
        for ox in 0..ow as usize {
            let (x0, x1) = xs[ox];
            let mut b: u32 = 0;
            let mut g: u32 = 0;
            let mut r: u32 = 0;
            let mut a: u32 = 0;
            let mut n: u32 = 0;
            for y in y0..y1 {
                let linha = origem.add(y * pitch);
                for x in x0..x1 {
                    let px = std::ptr::read_unaligned(linha.add(x * 4) as *const u32);
                    b += px & 0xff;
                    g += (px >> 8) & 0xff;
                    r += (px >> 16) & 0xff;
                    a += (px >> 24) & 0xff;
                    n += 1;
                }
            }
            let n = n.max(1);
            let p = ((a / n) << 24) | ((r / n) << 16) | ((g / n) << 8) | (b / n);
            std::ptr::write_unaligned(dest.add(ox * 4) as *mut u32, p);
        }
    }
}

#[no_mangle]
pub extern "system" fn captura_fechar(handle: isize) {
    if handle == 0 {
        return;
    }
    unsafe {
        drop(Box::from_raw(handle as *mut Duplicador));
    }
}

#[no_mangle]
pub extern "system" fn captura_erro(out: *mut u8, cap: usize) -> i32 {
    let texto = ULTIMO_ERRO.lock().map(|e| e.clone()).unwrap_or_default();
    escrever_saida(&texto, out, cap)
}

// Mantém o símbolo vivo caso o linker precise; não é usado em tempo de execução.
#[allow(dead_code)]
fn _silenciar(_: *const c_void) {}


#[no_mangle]
pub extern "C" fn captura_comparar(
    prev: *const u8,
    cur: *const u8,
    w: u32,
    h: u32,
    passo: u32,
    gx: u32,
    gy: u32,
    limiar: f32,
    tiles_out: *mut u32,
    tiles_cap: usize,
    tiles_count: *mut usize,
) -> i32 {
    if prev.is_null() || cur.is_null() || tiles_out.is_null() || tiles_count.is_null() {
        return -2;
    }
    if w == 0 || h == 0 || passo == 0 || gx == 0 || gy == 0 {
        return -2;
    }
    let passo = passo as usize;
    let w = w as usize;
    let h = h as usize;
    let gx = gx as usize;
    let gy = gy as usize;
    let sh = (h + passo - 1) / passo;
    let sw = (w + passo - 1) / passo;
    // ids por amostra
    let mut id_y = vec![0usize; sh];
    let mut id_x = vec![0usize; sw];
    for i in 0..sh {
        let v = (i * passo * gy) / h;
        id_y[i] = v.min(gy - 1);
    }
    for j in 0..sw {
        let v = (j * passo * gx) / w;
        id_x[j] = v.min(gx - 1);
    }
    // ys, xs por searchsorted
    let mut ys = vec![0usize; gy + 1];
    let mut xs = vec![0usize; gx + 1];
    for ty in 0..=gy {
        let mut pos = 0usize;
        while pos < sh && id_y[pos] < ty {
            pos += 1;
        }
        ys[ty] = pos;
    }
    for tx in 0..=gx {
        let mut pos = 0usize;
        while pos < sw && id_x[pos] < tx {
            pos += 1;
        }
        xs[tx] = pos;
    }

    unsafe {
        let mut count = 0usize;
        for ty in 0..gy {
            let ya = ys[ty];
            let yb = ys[ty + 1];
            if ya >= yb {
                continue;
            }
            for tx in 0..gx {
                let xa = xs[tx];
                let xb = xs[tx + 1];
                if xa >= xb {
                    continue;
                }
                // mean of dif block
                let mut soma: u64 = 0;
                let mut n: u64 = 0;
                for yy in ya..yb {
                    for xx in xa..xb {
                        let i_prev = (yy * passo) * w * 4 + (xx * passo) * 4;
                        let i_cur = i_prev;
                        // max over 3 channels
                        let mut mx: u32 = 0;
                        for c in 0..3usize {
                            let a = *prev.add(i_prev + c) as i32;
                            let b = *cur.add(i_cur + c) as i32;
                            let d = (a - b).abs() as u32;
                            if d > mx {
                                mx = d;
                            }
                        }
                        soma += mx as u64;
                        n += 1;
                    }
                }
                if n == 0 {
                    continue;
                }
                let media = (soma as f64) / (n as f64);
                if media > limiar as f64 {
                    if count < tiles_cap {
                        *tiles_out.add(count) = (ty * gx + tx) as u32;
                    }
                    count += 1;
                }
            }
        }
        *tiles_count = count;
    }
    0
}
