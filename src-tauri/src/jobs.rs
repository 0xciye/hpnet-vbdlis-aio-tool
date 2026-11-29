use crate::security::{app_data_root, mask_pii};
use chrono::Local;
use serde::Serialize;
use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter};
use uuid::Uuid;

#[derive(Debug, Clone, Serialize)]
pub struct JobLogEvent {
    pub job_id: String,
    pub tool: String,
    pub level: String,
    pub timestamp: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct JobProgressEvent {
    pub job_id: String,
    pub tool: String,
    pub current: usize,
    pub total: usize,
    pub stage: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct JobDoneEvent {
    pub job_id: String,
    pub tool: String,
    pub status: String,
    pub summary: serde_json::Value,
}

#[derive(Clone, Default)]
pub struct JobRegistry {
    tokens: Arc<Mutex<HashMap<String, Arc<AtomicBool>>>>,
}

impl JobRegistry {
    pub fn register(&self, job_id: &str) -> Arc<AtomicBool> {
        let flag = Arc::new(AtomicBool::new(false));
        if let Ok(mut guard) = self.tokens.lock() {
            guard.insert(job_id.to_string(), flag.clone());
        }
        flag
    }

    pub fn cancel(&self, job_id: &str) -> bool {
        if let Ok(guard) = self.tokens.lock() {
            if let Some(flag) = guard.get(job_id) {
                flag.store(true, Ordering::SeqCst);
                return true;
            }
        }
        false
    }

    pub fn cancel_all(&self) {
        if let Ok(guard) = self.tokens.lock() {
            for flag in guard.values() {
                flag.store(true, Ordering::SeqCst);
            }
        }
    }

    pub fn unregister(&self, job_id: &str) {
        if let Ok(mut guard) = self.tokens.lock() {
            guard.remove(job_id);
        }
    }
}

pub fn new_job_id() -> String {
    Uuid::new_v4().to_string()
}

pub fn job_temp_dir(job_id: &str) -> PathBuf {
    let dir = app_data_root().join("tmp").join(job_id);
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn cleanup_job_temp(job_id: &str) {
    let dir = app_data_root().join("tmp").join(job_id);
    if dir.exists() {
        let _ = fs::remove_dir_all(dir);
    }
}

pub fn emit_log(app: &AppHandle, job_id: &str, tool: &str, level: &str, msg: &str) {
    let event = JobLogEvent {
        job_id: job_id.to_string(),
        tool: tool.to_string(),
        level: level.to_string(),
        timestamp: Local::now().format("%H:%M:%S").to_string(),
        message: mask_pii(msg),
    };
    let _ = app.emit("job:log", event);
}

pub fn emit_progress(app: &AppHandle, job_id: &str, tool: &str, current: usize, total: usize, stage: &str) {
    let event = JobProgressEvent {
        job_id: job_id.to_string(),
        tool: tool.to_string(),
        current,
        total,
        stage: stage.to_string(),
    };
    let _ = app.emit("job:progress", event);
}

pub fn emit_done(app: &AppHandle, job_id: &str, tool: &str, status: &str, summary: serde_json::Value) {
    let event = JobDoneEvent {
        job_id: job_id.to_string(),
        tool: tool.to_string(),
        status: status.to_string(),
        summary,
    };
    let _ = app.emit("job:done", event);
}
