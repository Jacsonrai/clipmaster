from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional
import uuid


class AnalysisJob:
    def __init__(self, job_id: str, url: str):
        self.job_id = job_id
        self.url = url
        self.status = "queued"  # queued, processing, completed, failed
        self.stage = "Queued"
        self.percent = 0
        self.detail = "Analysis job queued..."
        self.logs: List[Dict[str, str]] = []
        self.result: Optional[Any] = None
        self.error: Optional[str] = None
        self.created_at = datetime.now(timezone.utc).isoformat()
        self.updated_at = self.created_at

        self.add_log(f"Job initialized for URL: {url}")

    def add_log(self, text: str, icon: str = "ℹ️"):
        now_str = datetime.now().strftime("%H:%M:%S")
        self.logs.append({
            "time": now_str,
            "text": text,
            "icon": icon,
        })
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def update(self, percent: int, stage: str, detail: str, log_icon: Optional[str] = None):
        self.percent = min(100, max(0, percent))
        self.stage = stage
        self.detail = detail
        self.status = "completed" if self.percent == 100 else "processing"
        self.add_log(f"[{stage}] {detail}", icon=log_icon or "⚡")

    def complete(self, result: Any):
        self.status = "completed"
        self.percent = 100
        self.stage = "Finished"
        self.detail = "Analysis complete! Top clips ready."
        self.result = result
        self.add_log("🎉 AI moment ranking completed successfully!", icon="✅")

    def fail(self, error_message: str):
        self.status = "failed"
        self.stage = "Failed"
        self.detail = f"Error: {error_message}"
        self.error = error_message
        self.add_log(f"❌ Analysis failed: {error_message}", icon="❌")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "stage": self.stage,
            "percent": self.percent,
            "detail": self.detail,
            "logs": self.logs,
            "error": self.error,
            "result": self.result.model_dump() if self.result and hasattr(self.result, "model_dump") else self.result,
        }


class JobManager:
    def __init__(self):
        self._jobs: Dict[str, AnalysisJob] = {}

    def create_job(self, url: str) -> AnalysisJob:
        job_id = uuid.uuid4().hex[:10]
        job = AnalysisJob(job_id, url)
        self._jobs[job_id] = job
        return job

    def get_job(self, job_id: str) -> Optional[AnalysisJob]:
        return self._jobs.get(job_id)


# Global singleton instance
job_manager = JobManager()
