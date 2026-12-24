"""The loopback ports are shared by all users of a computer: a copy of the app only
answers, and only finds, its own user's copy."""
import os
import socket
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import autostart                                              # noqa: E402


def old_server(test, answers):
    """A copy from before requests named a user: answers exact old request lines only."""
    srv = autostart._listener(0)
    test.addCleanup(srv.close)

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                reply = answers.get(conn.recv(64).decode().strip())
                if reply:
                    conn.sendall(reply)

    threading.Thread(target=serve, daemon=True).start()
    return srv.getsockname()[1]


class Instance(unittest.TestCase):
    def owner(self):
        state, srv = autostart.claim_instance(lambda: self.shown.set(), port=0)
        self.assertEqual(state, "owner")
        self.addCleanup(srv.close)
        return srv.getsockname()[1]

    def setUp(self):
        self.shown = threading.Event()

    def test_second_launch_raises_the_first(self):
        port = self.owner()
        self.assertEqual(autostart.claim_instance(lambda: None, port=port)[0], "running")
        self.assertTrue(self.shown.wait(2))

    def test_another_users_request_is_ignored(self):
        port = self.owner()
        for line in (b"show audiovane 000000000000\n", b"show audiovane\n"):
            with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
                c.sendall(line)
                self.assertEqual(c.recv(8), b"")
        self.assertFalse(self.shown.is_set())

    def test_another_users_copy_does_not_count_as_running(self):
        port = old_server(self, {"show audiovane 000000000000": b"ok\n"})
        self.assertEqual(autostart.claim_instance(lambda: None, port=port)[0], "unknown")

    def test_an_older_copy_is_still_found(self):
        port = old_server(self, {"show audiovane": b"ok\n"})
        self.assertEqual(autostart.claim_instance(lambda: None, port=port)[0], "running")


class Engine(unittest.TestCase):
    def setUp(self):
        self.stopped = threading.Event()
        self.srv = autostart.headless_serve({"pid": 7, "api": 8765}, self.stopped.set, port=0)
        self.addCleanup(self.srv.close)
        self.port = self.srv.getsockname()[1]

    def test_own_engine_is_found_and_stopped(self):
        self.assertEqual(autostart.headless_probe(self.port), {"pid": 7, "api": 8765})
        self.assertTrue(autostart.headless_stop(self.port))
        self.assertTrue(self.stopped.wait(2))

    def test_another_users_engine_is_left_alone(self):
        for line in (b"info audiovane 000000000000\n", b"stop audiovane 000000000000\n",
                     b"stop audiovane\n"):
            with socket.create_connection(("127.0.0.1", self.port), timeout=2) as c:
                c.sendall(line)
                self.assertEqual(c.recv(64), b"")
        self.assertFalse(self.stopped.is_set())

    def test_an_older_engine_is_still_found(self):
        port = old_server(self, {"info audiovane": b"headless pid=5 api=8000\n"})
        self.assertEqual(autostart.headless_probe(port), {"pid": 5, "api": 8000})


if __name__ == "__main__":
    unittest.main()
