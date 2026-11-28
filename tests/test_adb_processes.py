from toolscripts.adb import processes

PS_A = """USER           PID  PPID     VSZ    RSS WCHAN            ADDR S NAME
root             1     0 10904740  6128 0                   0 S init
u0_a123       4242   700 14612524 98000 0                   0 S com.example.app
u0_a123       4250   700 14612524 98000 0                   0 S com.example.app:remote
"""


def _fake_shell(replies):
    calls = []

    def capture(cmd, check):
        calls.append(cmd[4:])
        return replies.get(" ".join(cmd[4:]), "")

    return capture, calls


def test_uses_pidof_when_available(monkeypatch):
    capture, calls = _fake_shell({"pidof com.example.app": "4242\n"})
    monkeypatch.setattr(processes, "capture", capture)

    assert processes.find_app_pid("SER", "com.example.app") == "4242"
    assert calls == [["pidof", "com.example.app"]]


def test_falls_back_to_ps_all_and_matches_exact_name(monkeypatch):
    capture, calls = _fake_shell({"ps -A": PS_A})
    monkeypatch.setattr(processes, "capture", capture)

    assert processes.find_app_pid("SER", "com.example.app") == "4242"
    assert calls[:2] == [["pidof", "com.example.app"], ["ps", "-A"]]


def test_returns_none_when_not_running(monkeypatch):
    capture, _ = _fake_shell({"ps -A": PS_A, "ps": PS_A})
    monkeypatch.setattr(processes, "capture", capture)

    assert processes.find_app_pid("SER", "com.other.app") is None
