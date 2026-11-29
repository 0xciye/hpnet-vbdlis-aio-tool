use crate::browsers::{resolve_browser_launch, BrowserEngine};
use crate::jobs::{emit_log, emit_progress};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::PathBuf;
use std::process::Stdio;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use tauri::{AppHandle, Manager};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::process::Command;

#[derive(Debug, Serialize)]
struct RpcRequest {
    id: String,
    method: String,
    params: Value,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum WorkerMessage {
    Log { level: String, message: String },
    Progress { current: usize, total: usize, stage: String },
    Result { ok: bool, data: Option<Value>, error: Option<String> },
}

fn find_worker_script(app: &AppHandle) -> Result<PathBuf, String> {
    let mut candidates = Vec::new();
    if let Ok(res_dir) = app.path().resource_dir() {
        candidates.push(res_dir.join("resources").join("worker").join("hpnet-worker.cjs"));
        candidates.push(res_dir.join("worker").join("hpnet-worker.cjs"));
        candidates.push(res_dir.join("hpnet-worker.cjs"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("resources").join("worker").join("hpnet-worker.cjs"));
            candidates.push(dir.join("worker").join("hpnet-worker.cjs"));
        }
    }
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("resources")
            .join("worker")
            .join("hpnet-worker.cjs"),
    );
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("hpnet-worker")
            .join("dist")
            .join("hpnet-worker.cjs"),
    );
    for cand in candidates {
        if cand.is_file() {
            return Ok(cand);
        }
    }
    Err("Không tìm thấy hpnet-worker.cjs trong gói ứng dụng.".to_string())
}

fn find_node_executable(app: &AppHandle) -> Result<PathBuf, String> {
    let mut bundled = Vec::new();
    if let Ok(res_dir) = app.path().resource_dir() {
        bundled.push(res_dir.join("resources").join("bin").join("node.exe"));
        bundled.push(res_dir.join("bin").join("node.exe"));
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            bundled.push(dir.join("resources").join("bin").join("node.exe"));
            bundled.push(dir.join("bin").join("node.exe"));
        }
    }
    bundled.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("resources")
            .join("bin")
            .join("node.exe"),
    );
    for cand in bundled {
        if cand.is_file() {
            return Ok(cand);
        }
    }
    #[cfg(windows)]
    {
        for (var, sub) in [
            ("ProgramFiles", r"nodejs\node.exe"),
            ("ProgramFiles(x86)", r"nodejs\node.exe"),
            ("LocalAppData", r"Programs\nodejs\node.exe"),
        ] {
            if let Ok(base) = std::env::var(var) {
                let candidate = PathBuf::from(base).join(sub);
                if candidate.is_file() {
                    return Ok(candidate);
                }
            }
        }
    }
    Ok(PathBuf::from("node"))
}

pub async fn run_hpnet_rpc(
    app: &AppHandle,
    job_id: &str,
    tool_name: &str,
    method: &str,
    browser_id: &str,
    custom_browser_path: Option<&str>,
    mut params: Value,
    cancel_flag: Arc<AtomicBool>,
) -> Result<Value, String> {
    let browser = resolve_browser_launch(browser_id, custom_browser_path)?;
    let script = find_worker_script(app)?;
    let node_bin = find_node_executable(app)?;

    let sibling_modules = script
        .parent()
        .map(|p| p.join("node_modules"))
        .filter(|p| p.is_dir());
    let node_modules_dir = sibling_modules.unwrap_or_else(|| {
        script
            .parent()
            .and_then(|p| p.parent())
            .map(|p| p.join("node_modules"))
            .unwrap_or_else(|| PathBuf::from("."))
    });

    if let Some(obj) = params.as_object_mut() {
        obj.insert(
            "browser".to_string(),
            serde_json::json!({
                "id": browser.id,
                "name": browser.name,
                "engine": match browser.engine {
                    BrowserEngine::Chromium => "chromium",
                    BrowserEngine::Firefox => "firefox",
                },
                "executablePath": browser.executable_path,
            }),
        );
    }

    emit_log(
        app,
        job_id,
        tool_name,
        "info",
        &format!("Khởi chạy trình duyệt {} ở chế độ phiên trắng ({})...", browser.name, method),
    );

    let ledger_dir = crate::security::app_data_root().join("ledgers");
    crate::security::harden_user_directory(&ledger_dir);

    // Validate paths in sidecar RPC params before forwarding to Node worker
    if let Some(obj) = params.as_object() {
        if let Some(out_dir) = obj.get("outputDir").and_then(|v| v.as_str()) {
            crate::security::safe_output_path(out_dir).map_err(|e| e.to_string())?;
        }
        if let Some(custom_map) = obj.get("customTitleFolders").and_then(|v| v.as_object()) {
            for val in custom_map.values() {
                if let Some(dir) = val.as_str() {
                    if !dir.trim().is_empty() {
                        crate::security::safe_output_path(dir).map_err(|e| e.to_string())?;
                    }
                }
            }
        }
        if let Some(batches) = obj.get("batches").and_then(|v| v.as_array()) {
            for batch in batches {
                if let Some(folder) = batch.get("folder").and_then(|v| v.as_str()) {
                    crate::security::safe_existing_path(folder).map_err(|e| e.to_string())?;
                }
            }
        }
    }

    let mut cmd = Command::new(&node_bin);
    cmd.arg(&script)
        .env("HPNET_NODE_MODULES", &node_modules_dir)
        .env("HPNET_LEDGER_DIR", &ledger_dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = cmd.spawn().map_err(|e| {
        if e.kind() == std::io::ErrorKind::NotFound {
            "Không tìm thấy Node.js (node.exe). Vui lòng cài đặt Node.js LTS (https://nodejs.org) hoặc đặt node.exe vào thư mục bin/ cạnh ứng dụng.".to_string()
        } else {
            format!("Không khởi động được Node Playwright worker: {}", e)
        }
    })?;

    let mut stdin = child.stdin.take().ok_or("Không mở được stdin của worker")?;
    let stdout = child.stdout.take().ok_or("Không đọc được stdout của worker")?;
    let stderr = child.stderr.take();

    if let Some(err_stream) = stderr {
        let app_clone = app.clone();
        let jid = job_id.to_string();
        let tname = tool_name.to_string();
        tokio::spawn(async move {
            let mut reader = BufReader::new(err_stream).lines();
            while let Ok(Some(line)) = reader.next_line().await {
                if !line.trim().is_empty() {
                    emit_log(&app_clone, &jid, &tname, "warn", &line);
                }
            }
        });
    }

    let req = RpcRequest {
        id: job_id.to_string(),
        method: method.to_string(),
        params,
    };
    let line = serde_json::to_string(&req).map_err(|e| e.to_string())? + "\n";
    stdin.write_all(line.as_bytes()).await.map_err(|e| e.to_string())?;
    stdin.flush().await.map_err(|e| e.to_string())?;

    let mut lines = BufReader::new(stdout).lines();
    let mut final_result: Option<Result<Value, String>> = None;

    loop {
        if cancel_flag.load(Ordering::SeqCst) {
            let cancel_req = serde_json::json!({ "id": job_id, "method": "cancel", "params": {} });
            let _ = stdin.write_all((cancel_req.to_string() + "\n").as_bytes()).await;
            let _ = stdin.flush().await;
            let _ = child.kill().await;
            return Err("Người dùng đã hủy tác vụ HPNet.".to_string());
        }

        let next = tokio::time::timeout(std::time::Duration::from_millis(300), lines.next_line()).await;
        match next {
            Err(_) => continue,
            Ok(Ok(None)) => break,
            Ok(Err(e)) => {
                final_result = Some(Err(format!("Lỗi đọc dữ liệu từ worker: {}", e)));
                break;
            }
            Ok(Ok(Some(raw))) => {
                let trimmed = raw.trim();
                if trimmed.is_empty() {
                    continue;
                }
                match serde_json::from_str::<WorkerMessage>(trimmed) {
                    Ok(WorkerMessage::Log { level, message }) => {
                        emit_log(app, job_id, tool_name, &level, &message);
                    }
                    Ok(WorkerMessage::Progress { current, total, stage }) => {
                        emit_progress(app, job_id, tool_name, current, total, &stage);
                    }
                    Ok(WorkerMessage::Result { ok, data, error }) => {
                        if ok {
                            final_result = Some(Ok(data.unwrap_or(Value::Null)));
                        } else {
                            final_result = Some(Err(error.unwrap_or_else(|| "Tác vụ HPNet thất bại.".to_string())));
                        }
                        break;
                    }
                    Err(_) => {
                        emit_log(app, job_id, tool_name, "info", trimmed);
                    }
                }
            }
        }
    }

    drop(stdin);
    let _ = child.wait().await;
    final_result.unwrap_or_else(|| Err("Worker đóng đột ngột trước khi trả kết quả.".to_string()))
}
