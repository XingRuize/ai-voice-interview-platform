"""Account management from the server shell.
  python app/ops/manage.py create-admin <username>        (asks for the password, hidden)
  python app/ops/manage.py set-password <username>        (asks for the new password, hidden)
  python app/ops/manage.py list
  python app/ops/manage.py test-accounts                  (creates test_admin + 2 test participants; credentials -> data/db/test_accounts.txt)"""
import getpass, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from server import auth, db                     # noqa: E402
from server.config import DATA                  # noqa: E402


def ask_pw():
    a = getpass.getpass("新密码（至少8位）："); b = getpass.getpass("再输入一次：")
    if a != b or len(a) < 8: sys.exit("两次输入不一致或少于8位")
    return a


def create(username, role, pw, code=None):
    if db.q1("SELECT 1 FROM users WHERE username=?", (username,)): return False
    uid = db.run("INSERT INTO users(username,pw_hash,role,code,created_at) VALUES(?,?,?,?,?)", (username, auth.hash_password(pw), role, code, time.time()))
    if role == "participant": db.run("INSERT INTO interviews(user_id, created_at) VALUES(?,?)", (uid, time.time()))
    return True


cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "create-admin" and len(sys.argv) == 3:
    print("已创建" if create(sys.argv[2], "admin", ask_pw()) else "账号已存在")
elif cmd == "set-password" and len(sys.argv) == 3:
    db.run("UPDATE users SET pw_hash=? WHERE username=?", (auth.hash_password(ask_pw()), sys.argv[2])); print("已更新")
elif cmd == "list":
    for u in db.q("SELECT id, username, role, code, active FROM users ORDER BY id"): print(u)
elif cmd == "test-accounts":
    f = DATA / "db" / "test_accounts.txt"; lines = []
    for name, role, code in (("test_admin", "admin", None), ("test_p1", "participant", "T001"), ("test_p2", "participant", "T002")):
        pw = auth.random_password(12)
        if create(name, role, pw, code): lines.append("%s\t%s\t%s" % (role, name, pw))
    with open(f, "a") as fh: fh.write("\n".join(lines) + ("\n" if lines else ""))
    os.chmod(f, 0o600); print("测试账号已写入", f, "（%d 个新账号）" % len(lines))
else:
    print(__doc__)
