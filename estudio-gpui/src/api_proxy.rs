use axum::{
    body::Body,
    extract::State,
    http::{HeaderMap, StatusCode},
    response::Response,
    routing::{get, post},
    Router,
};
use std::sync::Arc;
use tokio::net::TcpListener;

#[derive(Clone)]
struct AppState {
    root: std::path::PathBuf,
    client: reqwest::Client,
}

pub fn start(root: std::path::PathBuf) {
    std::thread::spawn(move || {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
        rt.block_on(async move {
        let state = AppState {
            root,
            client: reqwest::Client::new(),
        };
        let app = Router::new()
            .route("/v1/models", get(models))
            .route("/v1/chat/completions", post(chat))
            .with_state(state);
        let listener = match TcpListener::bind("127.0.0.1:8090").await {
            Ok(l) => l,
            Err(_) => return,
        };
        let _ = axum::serve(listener, app).await;
        });
    });
}

fn auth_ok(headers: &HeaderMap, root: &std::path::Path) -> bool {
    let auth = headers.get("authorization").and_then(|v| v.to_str().ok()).unwrap_or("");
    let token = auth.strip_prefix("Bearer ").unwrap_or("").trim();
    if token.is_empty() {
        return false;
    }
    crate::local::apikeys::validate(root, token)
}

async fn models(State(state): State<AppState>, headers: HeaderMap) -> Response {
    // models endpoint: allow without key? Spec says GET /v1/models with Bearer. Require key for consistency.
    if !auth_ok(&headers, &state.root) {
        return Response::builder().status(StatusCode::UNAUTHORIZED).body(Body::from("unauthorized")).unwrap();
    }
    match state.client.get("http://127.0.0.1:8080/v1/models").send().await {
        Ok(resp) => {
            let status = resp.status();
            let bytes = resp.bytes().await.unwrap_or_default();
            Response::builder().status(status).body(Body::from(bytes)).unwrap()
        }
        Err(_) => Response::builder().status(StatusCode::BAD_GATEWAY).body(Body::from("backend down")).unwrap(),
    }
}

async fn chat(State(state): State<AppState>, headers: HeaderMap, body: String) -> Response {
    if !auth_ok(&headers, &state.root) {
        return Response::builder().status(StatusCode::UNAUTHORIZED).body(Body::from("unauthorized")).unwrap();
    }
    match state.client.post("http://127.0.0.1:8080/v1/chat/completions")
        .header("content-type", "application/json")
        .body(body)
        .send().await {
        Ok(resp) => {
            let status = resp.status();
            let bytes = resp.bytes().await.unwrap_or_default();
            Response::builder().status(status).body(Body::from(bytes)).unwrap()
        }
        Err(_) => Response::builder().status(StatusCode::BAD_GATEWAY).body(Body::from("backend down")).unwrap(),
    }
}