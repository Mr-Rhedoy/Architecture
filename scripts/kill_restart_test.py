#!/usr/bin/env python3
"""
QA3 crash test with a real `kill -9`.

  1. starts MeterFlow (jar) on an empty database,
  2. creates N customers on a usage plan and sends usage for each,
  3. starts the billing run and kills the JVM with SIGKILL while it is running,
  4. starts MeterFlow again and re-runs billing for the same run time,
  5. checks: exactly one invoice per customer, no duplicate periods, every event billed once,
     and the invoiced total equals the expected total computed here independently.

Usage: python3 scripts/kill_restart_test.py target/meterflow-1.0.0.jar [customers]
Needs an empty PostgreSQL database; set DB_URL / DB_USER / DB_PASSWORD (defaults: localhost meterflow_kill).
"""
import base64, json, os, random, signal, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

JAR = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 8000
BASE = "http://localhost:8080/api/v1"
ENV = dict(os.environ, DB_URL=os.environ.get("DB_URL", "jdbc:postgresql://localhost:5432/meterflow_kill"))
RUN_AT = None
AUTH = "Basic " + base64.b64encode(os.environ.get("MF_ADMIN", "admin:admin123").encode()).decode()  # HTTP Basic, operator account


def call(method, path, body=None, timeout=600):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": AUTH})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        t = r.read()
        return json.loads(t) if t else None


DB = ENV["DB_URL"].rsplit("/", 1)[1]
PSQL = os.environ.get("PSQL", "psql -h localhost -U postgres -tA")


def sql(q):
    """Checks go straight to the database, independent of the application under test."""
    return subprocess.run(PSQL.split() + ["-d", DB, "-c", q], capture_output=True, text=True, check=True).stdout.strip()


def start():
    p = subprocess.Popen(["java", "-jar", JAR, "--meterflow.billing.cron=-", "--logging.level.root=WARN"],
                         env=ENV, stdout=open("/tmp/kill-test-app.log", "a"), stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            urllib.request.urlopen("http://localhost:8080/actuator/health", timeout=1)
            return p
        except Exception:
            time.sleep(1)
    raise SystemExit("app did not start")


def main():
    global RUN_AT
    app = start()
    print(f"[1] app started (pid {app.pid}); seeding {N} customers")
    call("POST", "/metrics", {"code": "api_calls", "name": "API calls", "aggregation": "SUM", "filters": {}})
    call("POST", "/plans", {"code": "kt", "name": "Kill test", "currency": "BDT", "trialDays": 0, "definition": {
        "charges": [{"type": "flat_fee", "name": "Platform fee", "amount": "100"},
                    {"type": "per_unit", "name": "API calls", "metric": "api_calls", "unitPrice": "0.25"}]}})
    now = time.time()
    start_at = time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(now - 32 * 86400))
    RUN_AT = time.strftime("%Y-%m-%dT%H:00:00Z", time.gmtime(now - 3600))

    def seed(i):
        cid = f"kt{i:05d}"
        call("POST", "/customers", {"id": cid, "name": cid, "email": cid + "@example.com"})
        call("POST", "/subscriptions", {"customerId": cid, "planCode": "kt", "startAt": start_at, "autoConvert": True})
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(seed, range(N)))

    rnd = random.Random(42)
    events, expected = [], Decimal(0)
    occurred = time.strftime("%Y-%m-%dT12:00:00Z", time.gmtime(now - 20 * 86400))
    for i in range(N):
        qty = 0
        for j in range(3):
            q = rnd.randint(1, 400)
            qty += q
            events.append({"customerId": f"kt{i:05d}", "metric": "api_calls", "quantity": q, "timestamp": occurred,
                           "idempotencyKey": f"kt{i}-{j}", "properties": {}})
        expected += Decimal(100) + Decimal(qty) * Decimal("0.25")
    for k in range(0, len(events), 1000):
        call("POST", "/events/batch", {"events": events[k:k + 1000]})
    print(f"[2] {N} subscriptions, {len(events)} events; expected invoiced total BDT {expected}")

    # 3. start the run in the background and kill -9 part-way through
    runner = subprocess.Popen(["curl", "-s", "-XPOST", BASE + "/billing-runs", "-H", "Content-Type: application/json", "-H", "Authorization: " + AUTH,
                               "-d", json.dumps({"runAt": RUN_AT})], stdout=subprocess.DEVNULL)
    t0 = time.time()
    while True:
        n = int(sql("select count(*) from invoice"))
        if n >= N * 0.35 or time.time() - t0 > 120:
            break
        time.sleep(0.2)
    os.kill(app.pid, signal.SIGKILL)
    app.wait()
    runner.wait()
    print(f"[3] kill -9 sent after {time.time() - t0:.1f}s with {n} invoices written")

    # 4. restart and run the same billing time again
    app = start()
    hist = call("GET", "/billing-runs")
    print(f"[4] restarted; previous execution status after recovery: {hist[0]['status']}")
    t1 = time.time()
    res = call("POST", "/billing-runs", {"runAt": RUN_AT})
    print(f"    re-run: status {res['status']}, restarted={res['restarted']}, took {time.time() - t1:.1f}s")
    time.sleep(3)

    # 5. verify
    count = int(sql("select count(*) from invoice"))
    periods = int(sql("select count(distinct (subscription_id, period_start)) from invoice"))
    total = Decimal(sql("select coalesce(sum(total), 0) from invoice"))
    billed = int(sql("select count(*) from usage_event where invoice_id is not null and billing_status = 'BILLED'"))
    finalised = int(sql("select count(*) from invoice where status <> 'DRAFT'"))
    ok = count == N and periods == N and total == expected and billed == len(events) and finalised == N
    print(f"[5] invoices {count} (expected {N}), distinct periods {periods}, finalised {finalised}, "
          f"events billed {billed}/{len(events)}, total {total} vs expected {expected}")
    print("RESULT:", "PASS" if ok else "FAIL")
    app.send_signal(signal.SIGTERM)
    app.wait()
    sys.exit(0 if ok else 1)


main()
