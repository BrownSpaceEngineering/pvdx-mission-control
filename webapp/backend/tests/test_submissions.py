from __future__ import annotations

from tests.conftest import image_bytes

HEADERS = {"Content-Type": "application/octet-stream"}


def test_submission_starts_waiting_for_review(client):
    response = client.post("/public/submissions", content=image_bytes(), headers=HEADERS)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["state"] == "pending_review"
    assert body["status_text"] == "Waiting for the team to review it"
    status = client.get(f"/public/submissions/{body['id']}")
    assert status.status_code == 200 and status.json()["id"] == body["id"]


def test_old_8_bit_size_is_rejected(client):
    response = client.post("/public/submissions", content=bytes(16384), headers=HEADERS)
    assert response.status_code == 413


def test_short_image_is_rejected(client):
    response = client.post("/public/submissions", content=bytes(100), headers=HEADERS)
    assert response.status_code == 422
    assert "8192 bytes" in response.json()["detail"]


def test_submissions_are_rate_limited(client):
    for seed in range(3):
        assert client.post("/public/submissions", content=image_bytes(seed), headers=HEADERS).status_code == 201
    assert client.post("/public/submissions", content=image_bytes(9), headers=HEADERS).status_code == 429


def test_unknown_submission(client):
    assert client.get("/public/submissions/does-not-exist").status_code == 404


def test_students_cannot_see_the_queue_or_images(client):
    job_id = client.post("/public/submissions", content=image_bytes(), headers=HEADERS).json()["id"]
    assert client.get("/team/jobs").status_code == 401
    assert client.get(f"/team/jobs/{job_id}/image.png").status_code == 401
    assert client.post(f"/team/jobs/{job_id}/approve").status_code == 401


def test_team_review_and_preview(client, team_client):
    job_id = client.post("/public/submissions", content=image_bytes(), headers=HEADERS).json()["id"]
    pending = team_client.get("/team/jobs", params={"state": "pending_review"}).json()
    assert [j["id"] for j in pending] == [job_id]
    png = team_client.get(f"/team/jobs/{job_id}/image.png")
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    approved = team_client.post(f"/team/jobs/{job_id}/approve", json={"note": "nice"}).json()
    assert approved["state"] == "queued" and approved["reviewed_by"] == "ops"
    assert client.get(f"/public/submissions/{job_id}").json()["status_text"].startswith("Approved")
    again = team_client.post(f"/team/jobs/{job_id}/approve")
    assert again.status_code == 409


def test_rejected_images_are_final(client, team_client):
    job_id = client.post("/public/submissions", content=image_bytes(), headers=HEADERS).json()["id"]
    rejected = team_client.post(f"/team/jobs/{job_id}/reject").json()
    assert rejected["state"] == "rejected"
    status = client.get(f"/public/submissions/{job_id}").json()
    assert status["final"] is True and status["status_text"] == "Not approved by the team"
