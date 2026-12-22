#!/usr/bin/env python3
"""The foundation's fake controller extended with the mail routes.

Shapes come from tinyagentos/routes/mail.py: accounts, folders, messages,
single-message fetch, and send. Control: POST /__fake/mail {"seed": true}
| {"fail_accounts": true} | {"fail_folders": "id"} | {"fail_messages": "id"}
| {"fail_send": "text"} ; GET /__fake/mail -> recorded calls.
"""
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

lk = threading.RLock()
mail = {}

def seed():
    now = time.time()
    mail.clear()
    mail.update(
        accounts=[
            dict(id="acc_1", user_id="usr_1", display_name="Personal",
                 email_address="alex@example.com", imap_host="imap.example.com", imap_port=993,
                 imap_security="ssl", smtp_host="smtp.example.com", smtp_port=587,
                 smtp_security="starttls", username="alex@example.com", secret_name="sec_acc_1"),
            dict(id="acc_2", user_id="usr_1", display_name="Work",
                 email_address="alex@work.com", imap_host="imap.work.com", imap_port=993,
                 imap_security="ssl", smtp_host="smtp.work.com", smtp_port=587,
                 smtp_security="starttls", username="alex@work.com", secret_name="sec_acc_2"),
        ],
        folders={
            "acc_1": [
                dict(name="INBOX", messages=5, unseen=2),
                dict(name="Sent", messages=10, unseen=0),
                dict(name="Drafts", messages=2, unseen=0),
                dict(name="Archive", messages=50, unseen=0),
                dict(name="Spam", messages=3, unseen=0),
                dict(name="Trash", messages=1, unseen=0),
            ],
            "acc_2": [
                dict(name="INBOX", messages=8, unseen=3),
                dict(name="Sent", messages=20, unseen=0),
                dict(name="Drafts", messages=1, unseen=0),
                dict(name="Archive", messages=100, unseen=0),
                dict(name="Junk", messages=2, unseen=1),
                dict(name="Trash", messages=0, unseen=0),
            ],
        },
        messages={
            "acc_1": {
                "INBOX": [
                    dict(uid="u1", from_addr="Sam <sam@example.org>", to_addr="alex@example.com",
                         subject="Welcome to taOS", date="Mon, 15 Dec 2026 09:30:00 +0000",
                         snippet="Hi Alex, welcome to the new native mail app...",
                         seen=False, flagged=False, answered=False,
                         body_text="Hi Alex,\n\nWelcome to the new native mail app for taOS! This is a test message.\n\nBest,\nSam"),
                    dict(uid="u2", from_addr="Team <team@taos.dev>", to_addr="alex@example.com",
                         subject="Weekly sync notes", date="Fri, 13 Dec 2026 14:00:00 +0000",
                         snippet="Here are the notes from this week's sync meeting...",
                         seen=True, flagged=True, answered=False,
                         body_text="Here are the notes from this week's sync meeting.\n\n- Mail app parity\n- Calendar integration\n- Mobile layout"),
                    dict(uid="u3", from_addr="Security <security@taos.dev>", to_addr="alex@example.com",
                         subject="Security update required", date="Wed, 11 Dec 2026 10:15:00 +0000",
                         snippet="Please update your password...",
                         seen=True, flagged=False, answered=True,
                         body_text="Please update your password by end of week."),
                    dict(uid="u4", from_addr="Newsletter <news@taos.dev>", to_addr="alex@example.com",
                         subject="taOS December newsletter", date="Mon, 9 Dec 2026 08:00:00 +0000",
                         snippet="This month: new features, community updates...",
                         seen=False, flagged=False, answered=False,
                         body_text="This month: new features, community updates, and more."),
                    dict(uid="u5", from_addr="Support <support@taos.dev>", to_addr="alex@example.com",
                         subject="Your ticket #1234", date="Fri, 6 Dec 2026 16:45:00 +0000",
                         snippet="We've received your request...",
                         seen=True, flagged=False, answered=False,
                         body_text="We've received your request and will respond within 24 hours."),
                ],
                "Sent": [
                    dict(uid="s1", from_addr="alex@example.com", to_addr="sam@example.org",
                         subject="Re: Welcome to taOS", date="Mon, 15 Dec 2026 09:35:00 +0000",
                         snippet="Thanks Sam! Looking forward to it.",
                         seen=True, flagged=False, answered=False,
                         body_text="Thanks Sam! Looking forward to it.\n\n--\nAlex"),
                    dict(uid="s2", from_addr="alex@example.com", to_addr="team@taos.dev",
                         subject="Re: Weekly sync notes", date="Fri, 13 Dec 2026 14:10:00 +0000",
                         snippet="Great notes, thanks!",
                         seen=True, flagged=False, answered=False,
                         body_text="Great notes, thanks!\n\n--\nAlex"),
                ],
                "Drafts": [
                    dict(uid="d1", from_addr="alex@example.com", to_addr="support@taos.dev",
                         subject="Question about API", date="Mon, 15 Dec 2026 10:00:00 +0000",
                         snippet="Hi, I have a question...",
                         seen=True, flagged=False, answered=False,
                         body_text="Hi, I have a question about the API..."),
                    dict(uid="d2", from_addr="alex@example.com", to_addr="news@taos.dev",
                         subject="Feedback", date="Mon, 15 Dec 2026 10:05:00 +0000",
                         snippet="Great newsletter!",
                         seen=True, flagged=False, answered=False,
                         body_text="Great newsletter!"),
                ],
            },
            "acc_2": {
                "INBOX": [
                    dict(uid="w1", from_addr="Boss <boss@work.com>", to_addr="alex@work.com",
                         subject="Q4 Review", date="Mon, 15 Dec 2026 08:00:00 +0000",
                         snippet="Please prepare your Q4 review...",
                         seen=False, flagged=True, answered=False,
                         body_text="Please prepare your Q4 review by Friday."),
                    dict(uid="w2", from_addr="HR <hr@work.com>", to_addr="alex@work.com",
                         subject="Benefits enrollment", date="Fri, 13 Dec 2026 12:00:00 +0000",
                         snippet="Open enrollment starts Monday...",
                         seen=True, flagged=False, answered=False,
                         body_text="Open enrollment starts Monday. Please review your options."),
                    dict(uid="w3", from_addr="CI/CD <ci@work.com>", to_addr="alex@work.com",
                         subject="Build passed: taOS-mail #42", date="Thu, 12 Dec 2026 18:30:00 +0000",
                         snippet="Your build has passed...",
                         seen=True, flagged=False, answered=False,
                         body_text="Your build has passed. All tests green."),
                    dict(uid="w4", from_addr="Security <security@work.com>", to_addr="alex@work.com",
                         subject="Phishing awareness", date="Wed, 10 Dec 2026 09:00:00 +0000",
                         snippet="Reminder: don't click suspicious links...",
                         seen=False, flagged=False, answered=False,
                         body_text="Reminder: don't click suspicious links. Report any suspicious emails."),
                    dict(uid="w5", from_addr="Team Lead <lead@work.com>", to_addr="alex@work.com",
                         subject="Sprint planning tomorrow", date="Tue, 8 Dec 2026 15:00:00 +0000",
                         snippet="Sprint planning at 10am tomorrow...",
                         seen=True, flagged=False, answered=True,
                         body_text="Sprint planning at 10am tomorrow. Please come prepared."),
                    dict(uid="w6", from_addr="DevOps <devops@work.com>", to_addr="alex@work.com",
                         subject="Deploy scheduled", date="Mon, 6 Dec 2026 11:00:00 +0000",
                         snippet="Production deploy at 2pm...",
                         seen=True, flagged=False, answered=False,
                         body_text="Production deploy at 2pm. Please monitor."),
                    dict(uid="w7", from_addr="Payroll <payroll@work.com>", to_addr="alex@work.com",
                         subject="Pay stub available", date="Fri, 4 Dec 2026 14:00:00 +0000",
                         snippet="Your November pay stub is ready...",
                         seen=True, flagged=False, answered=False,
                         body_text="Your November pay stub is ready in the portal."),
                    dict(uid="w8", from_addr="IT <it@work.com>", to_addr="alex@work.com",
                         subject="VPN maintenance", date="Wed, 2 Dec 2026 10:00:00 +0000",
                         snippet="VPN will be down for maintenance...",
                         seen=False, flagged=False, answered=False,
                         body_text="VPN will be down for maintenance on Saturday 2-4am."),
                ],
                "Sent": [
                    dict(uid="ws1", from_addr="alex@work.com", to_addr="boss@work.com",
                         subject="Re: Q4 Review", date="Mon, 15 Dec 2026 08:15:00 +0000",
                         snippet="Will do, thanks!",
                         seen=True, flagged=False, answered=False,
                         body_text="Will do, thanks!\n\n--\nAlex"),
                ],
                "Drafts": [
                    dict(uid="wd1", from_addr="alex@work.com", to_addr="hr@work.com",
                         subject="Benefits question", date="Mon, 15 Dec 2026 10:00:00 +0000",
                         snippet="Hi, question about dental...",
                         seen=True, flagged=False, answered=False,
                         body_text="Hi, question about dental coverage..."),
                ],
                "Junk": [
                    dict(uid="j1", from_addr="Spammy <spam@bad.com>", to_addr="alex@work.com",
                         subject="You won!", date="Mon, 15 Dec 2026 07:00:00 +0000",
                         snippet="Click here to claim...",
                         seen=False, flagged=False, answered=False,
                         body_text="Click here to claim your prize!"),
                    dict(uid="j2", from_addr="Fake <fake@bad.com>", to_addr="alex@work.com",
                         subject="Urgent: account locked", date="Sun, 14 Dec 2026 22:00:00 +0000",
                         snippet="Your account will be closed...",
                         seen=True, flagged=False, answered=False,
                         body_text="Your account will be closed unless you verify."),
                ],
            },
        },
        posts=[],
        fail_accounts=False,
        fail_folders={},
        fail_messages={},
        fail_send=None,
    )


class H(fc.H):
    protocol_version = "HTTP/1.1"

    def r_GET(self, path, q):
        if path == "/api/mail/accounts":
            with lk:
                if mail["fail_accounts"]:
                    return self.send_json({"error": "database locked"}, 500)
                return self.send_json(mail["accounts"])
        if path == "/api/mail/accounts/acc_1/folders":
            with lk:
                if mail["fail_folders"].get("acc_1"):
                    return self.send_json({"error": "imap error: connection refused"}, 502)
                return self.send_json({"folders": mail["folders"]["acc_1"]})
        if path == "/api/mail/accounts/acc_2/folders":
            with lk:
                if mail["fail_folders"].get("acc_2"):
                    return self.send_json({"error": "imap error: connection refused"}, 502)
                return self.send_json({"folders": mail["folders"]["acc_2"]})
        if path.startswith("/api/mail/accounts/") and path.endswith("/messages"):
            parts = path.split("/")
            aid = parts[4]
            folder = q.get("folder", "INBOX")
            limit = int(q.get("limit", "100"))
            with lk:
                if mail["fail_messages"].get(aid):
                    return self.send_json({"error": "imap error: folder not found"}, 400)
                msgs = mail["messages"].get(aid, {}).get(folder, [])
                return self.send_json({"messages": msgs[:limit]})
        if path.startswith("/api/mail/accounts/") and "/messages/" in path:
            parts = path.split("/")
            aid = parts[4]
            uid = parts[6]
            folder = q.get("folder", "INBOX")
            with lk:
                msgs = mail["messages"].get(aid, {}).get(folder, [])
                for m in msgs:
                    if m["uid"] == uid:
                        m2 = dict(m)
                        m2["from"] = m2.pop("from_addr")
                        m2["to"] = m2.pop("to_addr")
                        m2["body_html"] = ""
                        return self.send_json(m2)
                return self.send_json({"error": "message not found"}, 404)
        return fc.H.r_GET(self, path, q)

    def r_POST(self, path, q):
        if path.startswith("/api/mail/accounts/") and path.endswith("/send"):
            parts = path.split("/")
            aid = parts[4]
            body = self.body()
            with lk:
                if mail["fail_send"] and body.get("to") == mail["fail_send"]:
                    return self.send_json({"error": "smtp error: recipient rejected"}, 400)
                mail["posts"].append(dict(body))
                return self.send_json({"status": "sent"})
        if path == "/api/mail/accounts":
            body = self.body()
            with lk:
                new_id = f"acc_{len(mail['accounts']) + 1}"
                acct = dict(
                    id=new_id, user_id="usr_1",
                    display_name=body.get("display_name", body["email_address"]),
                    email_address=body["email_address"],
                    imap_host=body["imap_host"], imap_port=body["imap_port"],
                    imap_security=body["imap_security"],
                    smtp_host=body["smtp_host"], smtp_port=body["smtp_port"],
                    smtp_security=body["smtp_security"],
                    username=body["username"],
                    secret_name=f"sec_{new_id}",
                )
                mail["accounts"].append(acct)
                return self.send_json(acct, 201)
        return fc.H.r_POST(self, path, q)

    def r_DELETE(self, path, q):
        if path.startswith("/api/mail/accounts/") and path.count("/") == 4:
            parts = path.split("/")
            aid = parts[4]
            with lk:
                mail["accounts"] = [a for a in mail["accounts"] if a["id"] != aid]
                mail["folders"].pop(aid, None)
                mail["messages"].pop(aid, None)
                return self.send_json({"status": "deleted"})
        return fc.H.r_DELETE(self, path, q)

    def control(self, verb, path):
        if path == "/__fake/mail":
            if verb == "GET":
                with lk:
                    return self.send_json(dict(posts=mail["posts"]))
            b = self.body()
            if b.get("seed"):
                with lk:
                    seed()
            if b.get("fail_accounts") is not None:
                with lk:
                    mail["fail_accounts"] = b["fail_accounts"]
            if "fail_folders" in b:
                with lk:
                    mail["fail_folders"] = b["fail_folders"]
            if "fail_messages" in b:
                with lk:
                    mail["fail_messages"] = b["fail_messages"]
            if "fail_send" in b:
                with lk:
                    mail["fail_send"] = b["fail_send"]
            return self.send_json({"ok": True})
        return fc.H.control(self, verb, path)


def main():
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    fc.reset()
    seed()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
