import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app import app

client = TestClient(app)


def test_home_page():
    print("--> Testing GET / (HTML review interface)...")
    resp = client.get("/")
    assert resp.status_code == 200
    assert "AI Clip Selection Engine" in resp.text
    assert "YouTube or Facebook Video URL" in resp.text
    assert "Music / Chorus Mode" in resp.text
    print("✓ Home page loaded successfully!")


def test_health_endpoint():
    print("--> Testing GET /api/health...")
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert "ffmpeg" in data
    assert "whisper" in data
    assert "ollama" in data
    assert "system" in data
    print(f"✓ Health endpoint returned status: {data['status']}")
    print(f"  FFmpeg available: {data['ffmpeg']['available']}")
    print(f"  RAM available: {data['system']['ram_available_gb']} GB")
    print(f"  Disk free: {data['system']['disk_free_gb']} GB")


def test_analyses_list_endpoint():
    print("--> Testing GET /api/analyses and /api/analyses/{video_id}...")
    resp = client.get("/api/analyses")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    
    # Test retrieving existing analysis and checking SEO fields
    if len(resp.json()) > 0:
        vid_id = resp.json()[0]["video_id"]
        detail_resp = client.get(f"/api/analyses/{vid_id}")
        assert detail_resp.status_code == 200
        detail_data = detail_resp.json()
        clips = detail_data.get("clips", [])
        if clips:
            assert "best_title" in clips[0] and clips[0]["best_title"], "Clip missing best_title"
            assert "search_keywords" in clips[0] and isinstance(clips[0]["search_keywords"], list), "Clip missing search_keywords"
            assert len(clips[0]["search_keywords"]) > 0, "Clip search_keywords should not be empty"
    print("✓ Analyses listing and SEO metadata inspection passed!")


def test_export_endpoints():
    print("--> Testing Clip Export & Download API endpoints...")
    # Validation error test
    resp = client.post("/api/clips/export", json={
        "video_id": "test_dummy",
        "clip_id": "clip_1",
        "start_time": 30.0,
        "end_time": 10.0,
        "format_type": "shorts_vertical"
    })
    assert resp.status_code == 400, "Expected 400 when end_time <= start_time"

    # Non-existent download test
    resp_dl = client.get("/api/clips/download/nonexistent_clip.mp4")
    assert resp_dl.status_code == 404, "Expected 404 for nonexistent clip file"

    # End-to-end synthetic export test
    import subprocess
    from config import DOWNLOADS_DIR, FFMPEG_PATH
    test_video_path = DOWNLOADS_DIR / "dummy_vid_video.mp4"
    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "lavfi", "-i", "testsrc=duration=4:size=1280x720:rate=30",
        "-f", "lavfi", "-i", "sine=frequency=1000:duration=4",
        "-c:v", "libx264", "-c:a", "aac",
        str(test_video_path)
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    try:
        resp_export = client.post("/api/clips/export", json={
            "video_id": "dummy_vid",
            "clip_id": "clip_test_1",
            "start_time": 1.0,
            "end_time": 3.0,
            "title": "My Awesome Short",
            "format_type": "shorts_vertical"
        })
        assert resp_export.status_code == 200, f"Export failed: {resp_export.text}"
        export_data = resp_export.json()
        assert export_data["status"] == "completed"
        assert "download_url" in export_data
        assert export_data["format_type"] == "shorts_vertical"

        # Test downloading the rendered file
        download_resp = client.get(export_data["download_url"])
        assert download_resp.status_code == 200
        assert download_resp.headers["content-type"] == "video/mp4"
        assert len(download_resp.content) > 1024
    finally:
        if test_video_path.exists():
            test_video_path.unlink()

    print("✓ Clip Export & Download API endpoints passed!")


def test_logo_endpoints():
    print("--> Testing Watermark Logo API endpoints...")
    # Test status initially
    resp = client.get("/api/logo/status")
    assert resp.status_code == 200
    assert "has_logo" in resp.json()

    # Create dummy PNG bytes
    import io
    dummy_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"

    # Test upload
    upload_resp = client.post(
        "/api/logo/upload",
        files={"file": ("logo.png", io.BytesIO(dummy_png), "image/png")}
    )
    assert upload_resp.status_code == 200
    assert upload_resp.json()["has_logo"] is True

    # Test get current logo
    curr_resp = client.get("/api/logo/current")
    assert curr_resp.status_code == 200

    # Test status after upload
    status_resp = client.get("/api/logo/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["has_logo"] is True

    # Test delete logo
    del_resp = client.delete("/api/logo/current")
    assert del_resp.status_code == 200
    assert del_resp.json()["has_logo"] is False
    print("✓ Watermark Logo API endpoints passed!")


def test_custom_prompt_api():
    print("--> Testing Custom Prompt in API endpoints...")
    # Test start endpoint accepting custom_prompt
    resp = client.post("/api/analyze/start", json={
        "url": "https://www.youtube.com/watch?v=kR8bhkVAgBY",
        "custom_prompt": "Funny moments from Kai Cenat GTA 6 marathon. Memorable quotes.",
        "min_duration": 20,
        "max_duration": 60,
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "job_id" in data
    assert data["status"] == "started"

    # Test home page has custom prompt textarea and facecam split option
    home_resp = client.get("/")
    assert home_resp.status_code == 200
    assert "custom-prompt" in home_resp.text
    assert "What to look for in this video" in home_resp.text
    assert "Kai Cenat" in home_resp.text
    assert "facecam_split" in home_resp.text
    print("✓ Custom Prompt API and Home Page elements passed!")


def test_facecam_split_export_and_detect_api():
    print("--> Testing Facecam Detect & Split-Screen Export API endpoints...")
    import subprocess
    from config import DOWNLOADS_DIR, FFMPEG_PATH

    test_vid_id = "dummy_pip_vid"
    test_video_path = DOWNLOADS_DIR / f"{test_vid_id}_video.mp4"
    cmd = [
        FFMPEG_PATH, "-y",
        "-f", "lavfi", "-i", "testsrc2=duration=4:size=1280x720:rate=15",
        "-f", "lavfi", "-i", "color=c=#243248:s=320x180:d=4:r=15",
        "-f", "lavfi", "-i", "color=c=#d69974:s=110x130:d=4:r=15",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
        "-filter_complex",
        "[1:v][2:v]overlay=x='105+18*sin(t*4)':y=25[cam];[0:v][cam]overlay=0:0[v]",
        "-map", "[v]", "-map", "3:a",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
        str(test_video_path),
    ]
    subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

    try:
        detect_resp = client.get(f"/api/video/{test_vid_id}/detect-facecam")
        assert detect_resp.status_code == 200
        d_data = detect_resp.json()
        assert d_data["video_available"] is True
        assert d_data["detected"] is True

        export_resp = client.post("/api/clips/export", json={
            "video_id": test_vid_id,
            "clip_id": "clip_cam_1",
            "start_time": 0.5,
            "end_time": 3.0,
            "title": "Streamer Facecam Reaction",
            "format_type": "facecam_split",
            "facecam_placement": "bottom",
            "facecam_corner": "auto",
        })
        assert export_resp.status_code == 200, f"Facecam export failed: {export_resp.text}"
        exp = export_resp.json()
        assert exp["facecam_detected"] is True
        assert exp["format_type"] == "facecam_split"
        assert exp["facecam_placement"] == "bottom"
    finally:
        if test_video_path.exists():
            test_video_path.unlink()

    print("✓ Facecam Detect & Split-Screen Export API tests passed!")


if __name__ == "__main__":
    test_home_page()
    test_health_endpoint()
    test_analyses_list_endpoint()
    test_export_endpoints()
    test_logo_endpoints()
    test_custom_prompt_api()
    test_facecam_split_export_and_detect_api()
    print("\nALL API ENDPOINT TESTS PASSED SUCCESSFULLY! ✨")
