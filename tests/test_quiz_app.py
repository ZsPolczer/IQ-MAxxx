import time

from fastapi.testclient import TestClient

from server.app import app


def wait_for(client: TestClient, predicate, timeout: float = 10.0) -> dict:
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = client.get("/api/state").json()["state"]
        if predicate(last):
            return last
        time.sleep(0.05)
    raise AssertionError(f"timed out; last state={last}")


def test_quiz_app_mock_flow(monkeypatch):
    monkeypatch.setenv("ZOMI_MOCK", "1")
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "IQ MAXXING" in page.text
        assert client.get("/quiz").status_code == 200
        assert client.get("/static/css/quiz.css").status_code == 200
        assert client.get("/static/js/quiz.js").status_code == 200
        control_page = client.get("/control")
        assert control_page.status_code == 200
        assert "quiz-card" in control_page.text

        state = wait_for(
            client,
            lambda s: s.get("quiz_mode") and s["state"] == "question",
        )
        assert state["round_id"] >= 1
        health = client.get("/api/health").json()
        assert health["quiz_mode"] is True
        assert health["bridge"]["name"] == "mock"
        config = client.get("/api/config").json()
        assert config["quiz_mode"] is True
        assert config["quiz"]["commands"] == [
            "!1", "!2", "!3", "!4", "!a", "!b", "!c", "!d",
        ]
        assert config["quiz"]["disclaimer"]

        with client.websocket_connect("/ws") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"
            assert hello["config"]["quiz_mode"] is True
            assert hello["state"]["quiz_mode"] is True
            assert "answer" not in hello["state"]["question"]

        state = client.get("/api/state").json()["state"]
        assert state["round_id"] >= 1
        assert "answer" not in state["question"]
        assert len(state["question"]["options"]) == 4

        # Plain comments do not count.
        assert client.post(
            "/api/mock/comment",
            json={"user_id": "alice", "nickname": "Alice", "text": "hello"},
        ).status_code == 200
        assert client.get("/api/state").json()["state"]["answers_count"] == 0

        # Alice answers with option 1 (!1). A duplicate from Alice is ignored.
        assert client.post(
            "/api/mock/comment",
            json={"user_id": "alice", "nickname": "Alice", "text": "!1"},
        ).status_code == 200
        state = wait_for(client, lambda s: s["answers_count"] >= 1)
        assert client.post(
            "/api/mock/comment",
            json={"user_id": "alice", "nickname": "Alice", "text": "!2"},
        ).status_code == 200

        current = app.state.rounds.current
        correct_index = int(current["answer"])
        alice_was_correct = correct_index == 0
        assert client.post(
            "/api/mock/comment",
            json={
                "user_id": "bob",
                "nickname": "Bobby",
                "text": f"!{correct_index + 1}",
            },
        ).status_code == 200
        wait_for(client, lambda s: s["answers_count"] >= 2)

        assert client.post("/api/control/skip").status_code == 200
        state = wait_for(client, lambda s: s["state"] == "result")
        result = state["result"]
        assert result["correct_index"] == correct_index
        assert result["correct_text"] == current["options"][correct_index]
        awards = {a["user_id"]: a for a in result["awards"]}
        assert awards["bob"]["correct"] is True
        assert awards["bob"]["points"] >= 10
        assert awards["alice"]["correct"] is alice_was_correct
        if not alice_was_correct:
            assert awards["alice"]["points"] == 0
        board = state["leaderboard"]
        assert {row["user_id"] for row in board} == {"alice", "bob"}
        if not alice_was_correct:
            assert board[0]["user_id"] == "bob"
        assert all(row["iq"]["fictional"] is True for row in board)
        assert board[0]["iq"]["range"]

        assert client.post("/api/control/start").status_code == 200
        state = wait_for(
            client, lambda s: s["state"] == "question" and s["round_id"] >= 2
        )
        assert state["answers_count"] == 0
        assert state["result"] is None

        assert client.post("/api/control/pause").status_code == 200
        state = wait_for(client, lambda s: s["paused"] is True)
        assert state["deadline"] is None and state["remaining"] is not None
        assert client.post("/api/control/resume").status_code == 200
        wait_for(
            client, lambda s: s["paused"] is False and s["deadline"] is not None
        )

        assert client.post("/api/control/kill").status_code == 200
        state = wait_for(client, lambda s: s["state"] == "emergency")
        assert state["killed"] is True
        assert client.post("/api/control/reset").status_code == 200
        state = wait_for(
            client, lambda s: s["state"] == "waiting" and not s["killed"]
        )
        assert state["leaderboard"] == []
        assert state["round_id"] == 0
