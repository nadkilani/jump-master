"""A model server on 127.0.0.1 for the worker tests: OpenAI Chat Completions,
streamed. It plans with scripted command lines and answers decision questions
(the structured decider's JSON). Records every request: path, headers, body.

    with MockModel(plan=['done "Opened"']) as m:
        url = m.url            # http://127.0.0.1:<port>/v1
        ... m.requests, m.decisions()
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class MockModel:
    def __init__(self, plan=('done "ok"',), done=0.95, risk=0, redirect=None, error=None):
        self.plan = list(plan)
        self.done, self.risk, self.redirect = done, risk, redirect
        self.error = error  # (status, body): the answer once the plan has run out
        self.refusals = {}  # turn -> [(status, body), ...]: answers before that turn's line, each once
        self.requests = []
        self.turn = 0
        self.again = set()  # the refusals after which a line was given once more
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("content-length") or 0))
                try:
                    payload = json.loads(body)
                except ValueError:
                    payload = None
                owner.requests.append({"path": self.path, "headers": dict(self.headers), "body": payload})
                if owner.redirect:
                    self.send_response(307)
                    self.send_header("location", owner.redirect)
                    self.send_header("content-length", "0")
                    self.end_headers()
                    return
                refused = owner.refusals.get(owner.turn)
                if refused or (owner.error and owner.turn >= len(owner.plan)):
                    status, body = refused.pop(0) if refused else owner.error
                    data = json.dumps(body).encode()
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                text = owner.answer(payload or {})
                events = [{"choices": [{"delta": {"content": text}, "finish_reason": None}]},
                          {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
                out = "".join("data: " + json.dumps(e) + "\n\n" for e in events) + "data: [DONE]\n\n"
                data = out.encode()
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/v1" % self.server.server_address[1]

    @staticmethod
    def is_decision(payload):
        msgs = payload.get("messages") or []
        return bool(msgs) and "Evaluate each question" in json.dumps(msgs[0])

    def answer(self, payload):
        if self.is_decision(payload):
            user = payload["messages"][-1]["content"]
            if isinstance(user, list):
                user = next(p["text"] for p in user if p.get("type") == "text")
            questions = json.loads(user)["questions"]
            rows = []
            for q in questions:
                row = {"name": q["name"], "type": q["type"]}
                if q["type"] == "predicate":
                    row["probability"] = self.done
                elif q["type"] == "score":
                    row["score"] = self.risk
                else:
                    row["choice"] = q["options"][0]
                rows.append(row)
            return json.dumps({"answers": rows})
        # As a model that reads its feedback: a page that did not open is opened once more, and a click that was not
        # sent, because the browser had not drawn the page it was meant for, is made once more on the next picture.
        last = json.dumps((payload.get("messages") or [{}])[-1])
        before = self.plan[self.turn - 1] if self.turn else ""
        for why, line in (("page_not_opened", 'open "'), ("stale_target", "click ")):
            if why in last and before.startswith(line) and why not in self.again:
                self.again.add(why)
                return before + "\n"
        line = self.plan[min(self.turn, len(self.plan) - 1)]
        self.turn += 1
        return line + "\n"

    def decisions(self):
        return [r for r in self.requests if r["body"] and self.is_decision(r["body"])]

    def plans(self):
        return [r for r in self.requests if r["body"] and not self.is_decision(r["body"])]

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
